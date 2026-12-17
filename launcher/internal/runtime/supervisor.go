package runtime

import (
	"bytes"
	"context"
	"errors"
	"fmt"
	"log/slog"
	"os/exec"
	"path/filepath"
	"slices"
	"sync"
	"syscall"
	"time"

	"github.com/m-this/tf2-archipelago/bridge"
	"github.com/m-this/tf2-archipelago/bridge/config"
	"github.com/m-this/tf2-archipelago/fakeroom"
	"github.com/m-this/tf2-archipelago/gamedata"
	"github.com/m-this/tf2-archipelago/launcher/internal/assets"
	"github.com/m-this/tf2-archipelago/launcher/internal/release"
	"github.com/m-this/tf2-archipelago/launcher/internal/settings"
	"github.com/m-this/tf2-archipelago/launcher/internal/srcdsconfig"
	"github.com/m-this/tf2-archipelago/launcher/internal/tailscalefastdl"
)

// roomCloseGrace bounds the wait when the test room is asked to stop.
const roomCloseGrace = 3 * time.Second

// Line is one entry for the log view: where it came from and what it said.
type Line struct {
	At     time.Time
	Source string
	Text   string
}

// Sink receives every line the bridge and the game server produce. It is
// called from several goroutines, so an implementation that touches a window
// has to hand the line to the UI thread itself.
type Sink func(Line)

// Supervisor owns the pair of processes: the bridge in this process, and the
// game server beside it. Start and Stop are what the buttons call, so both are
// safe to call twice and safe to call from the UI thread.
type Supervisor struct {
	settings settings.Settings
	logger   *slog.Logger
	sink     Sink

	mu          sync.Mutex
	startCancel context.CancelFunc
	startDone   chan struct{}
	starting    bool
	cancel      context.CancelFunc
	done        chan struct{}
	running     bool
	stopped     bool // a Stop the operator asked for, so the exit is not an error

	configureTailscale tailscaleConfigure
	disableTailscale   tailscaleDisable

	// releaseOnce asks GitHub about a newer launcher once per process, on the
	// first start, and says so in the log when there is one.
	releaseOnce sync.Once
}

// NewSupervisor returns a stopped supervisor. sink may be nil.
func NewSupervisor(s settings.Settings, logger *slog.Logger, sink Sink) *Supervisor {
	if sink == nil {
		sink = func(Line) {}
	}
	return &Supervisor{
		settings:           s,
		logger:             logger,
		sink:               sink,
		configureTailscale: tailscalefastdl.Configure,
		disableTailscale:   tailscalefastdl.Disable,
	}
}

// Settings returns the settings the next Start will use.
func (s *Supervisor) Settings() settings.Settings {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.settings
}

// SetSettings replaces them. A running server keeps the ones it started with
// until the next Start.
func (s *Supervisor) SetSettings(next settings.Settings) {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.settings = next
}

// Running reports whether the pair is starting or up. Setup counts so the UI
// presents Stop instead of offering a second concurrent Start.
func (s *Supervisor) Running() bool {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.starting || s.running
}

// Start brings up the bridge and the game server. It returns once both have
// been launched; onExit fires later, on the goroutine that watched them, with
// the reason they stopped (nil for a Stop the operator asked for).
func (s *Supervisor) Start(onExit func(error)) error {
	s.mu.Lock()
	if s.starting || s.running {
		s.mu.Unlock()
		return errors.New("the server is already running")
	}
	current := s.settings
	setupCtx, cancelSetup := context.WithCancel(context.Background())
	startDone := make(chan struct{})
	s.starting, s.startCancel, s.startDone = true, cancelSetup, startDone
	s.mu.Unlock()

	defer close(startDone)
	defer cancelSetup()
	funnelActive, handedOff := false, false
	defer func() {
		if funnelActive && !handedOff {
			stopTailscaleFastDLWith(setupCtx, current, s.emitWithContext, s.disableTailscale)
		}
	}()

	// Funnel may invoke the Tailscale CLI for up to twenty seconds. It must run
	// outside s.mu: the Windows event loop calls Running while this is in
	// progress, and holding the mutex there freezes the whole settings window.
	prepared, err := prepareTailscaleFastDLWith(setupCtx, current, s.emit, s.configureTailscale)
	if err != nil {
		return s.finishStart(err)
	}
	current = prepared
	funnelActive = current.TailscaleFastDL
	cfg, err := bridgeConfigReplacingStale(setupCtx, current, s.emit)
	if err != nil {
		return s.finishStart(err)
	}
	// The game server reads server.cfg once, at its own startup, so the file
	// has to hold the settings this start is using. Rendering it here rather
	// than once per launcher run is what makes a class unticked in the
	// interface reach the server it is unticked for.
	if err := srcdsconfig.Install(current); err != nil {
		return s.finishStart(err)
	}
	ctxRoom, cancelRoom := context.WithCancel(context.Background())
	room, err := StartTestRoom(ctxRoom, current, &cfg, s.emit)
	if err != nil {
		cancelRoom()
		return s.finishStart(err)
	}
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan struct{})
	stopRoom := testRoomStopper(cancelRoom, room)
	s.mu.Lock()
	if !s.starting {
		s.mu.Unlock()
		cancel()
		stopRoom()
		return nil
	}
	s.starting, s.startCancel, s.startDone = false, nil, nil
	s.cancel, s.done, s.running, s.stopped = cancel, done, true, false
	s.announceRelease()
	s.mu.Unlock()
	handedOff = true

	s.emit("starting the bridge and the game server")
	// The reach asked for is not always the one the server gets, and the
	// difference is invisible everywhere else: srcds says nothing about a
	// token it was never given.
	if current.EffectiveReach() != current.SrcdsReach {
		s.emit("no login token, so the server stays on the local network: " +
			string(current.SrcdsReach) + " needs one from steamcommunity.com/dev/managegameservers")
	}
	s.launchProcesses(ctx, current, cfg, cancel, done, stopRoom, onExit)
	return nil
}

// finishStart releases the short-lived starting reservation. Stop clears that
// reservation before cancelling setup, in which case cancellation is an
// operator-requested stop rather than a startup error to show in the UI.
func (s *Supervisor) finishStart(err error) error {
	s.mu.Lock()
	stopped := !s.starting
	s.starting, s.startCancel, s.startDone = false, nil, nil
	s.mu.Unlock()
	if stopped {
		return nil
	}
	return err
}

func (s *Supervisor) launchProcesses(ctx context.Context, current settings.Settings, cfg config.Config,
	cancel context.CancelFunc, done chan struct{}, stopRoom func(), onExit func(error),
) {
	/* Each of these outlives this call, so a panic on any of them takes the
	   launcher down with the server it is supervising. guard turns that into a
	   line in the log a debug bundle carries. */
	bridgeErr, srcdsErr := make(chan error, 1), make(chan error, 1)
	navigationRefresh := make(chan struct{}, 1)
	srcdsSink := func(line Line) {
		s.sink(line)
		if isMVMMapChange(line) {
			select {
			case navigationRefresh <- struct{}{}:
			default:
			}
		}
	}
	go Guard("the bridge", s.emit, func() {
		bridgeErr <- bridge.Run(ctx, cfg, s.bridgeLogger())
	})
	go Guard("the game server", s.emit, func() {
		srcdsErr <- runSrcdsWithSink(ctx, current, s.logger, srcdsSink)
	})
	go Guard("the defender navigation refresher", s.emit, func() {
		s.watchNavigationRefresh(ctx, current, navigationRefresh)
	})
	go Guard("the SourceMod error watcher", s.emit, func() {
		watchSourcemodErrors(ctx, filepath.Join(current.InstallRoot, "tf-dedicated"), s.sink)
	})
	go Guard("the download server", s.emit, func() {
		serveFastDL(ctx, current, s.emit)
	})

	go Guard("the supervisor", s.emit, func() {
		s.await(ctx, session{
			cancel:    cancel,
			done:      done,
			bridgeErr: bridgeErr,
			srcdsErr:  srcdsErr,
			stopRoom:  stopRoom,
			onExit:    onExit,
			settings:  current,
		})
	})
}

// exitGrace bounds the wait for the second half to exit. Longer than the delay
// os/exec gives a signalled process group before it kills it, so the wait ends
// because the process is gone rather than because this gave up.
const exitGrace = 20 * time.Second

// session is what await needs to see one run through to its end.
type session struct {
	cancel    context.CancelFunc
	done      chan struct{}
	bridgeErr chan error
	srcdsErr  chan error
	stopRoom  func()
	onExit    func(error)
	settings  settings.Settings
}

// await watches the pair and reports why they stopped. Whichever of the two
// ends first ends the other: a bridge with no server has nothing to serve, and
// a server with no bridge records nothing. It returns once both are gone.
func (s *Supervisor) await(ctx context.Context, run session) {
	defer close(run.done)
	defer run.stopRoom()

	var reason error
	select {
	case err := <-run.bridgeErr:
		reason = wrapExit("bridge", err)
	case err := <-run.srcdsErr:
		reason = wrapExit("game server", err)
	}
	run.cancel()

	/* Then the other one, because Stop waits on this and its caller was told
	the server is down when it returns.

	The bridge is almost always the one that ends first: it is a goroutine
	watching a context, where the game server is a shell script that has to be
	signalled, pass the signal to srcds, and be reaped. Closing here on the
	first of the two meant Stop returned while the game server still held the
	game port and the rcon port, and the Start after it bound neither. */
	select {
	case <-run.bridgeErr: //nolint:errcheck // the first exit is the reason; this one only says it stopped too
	case <-run.srcdsErr: //nolint:errcheck // as above
	case <-time.After(exitGrace):
		s.emit("the game server has not exited yet, carrying on without it")
	}
	stopTailscaleFastDLWith(ctx, run.settings, s.emitWithContext, s.disableTailscale)

	s.mu.Lock()
	asked := s.stopped
	s.running = false
	s.mu.Unlock()

	switch {
	case asked:
		reason = nil
		s.emit("stopped")
	case reason != nil:
		s.emit(reason.Error())
	}
	if run.onExit != nil {
		run.onExit(reason)
	}
}

func (s *Supervisor) emitWithContext(_ context.Context, text string) {
	s.emit(text)
}

func testRoomStopper(cancel context.CancelFunc, room *fakeroom.Room) func() {
	return func() {
		cancel()
		if room != nil {
			closeTestRoom(room)
		}
	}
}

// Stop takes both down and waits for them. Stopping a stopped supervisor does
// nothing.
func (s *Supervisor) Stop() {
	s.mu.Lock()
	if s.starting {
		s.starting = false
		cancel, done := s.startCancel, s.startDone
		s.mu.Unlock()

		s.emit("stopping")
		cancel()
		<-done
		s.emit("stopped")
		return
	}
	if !s.running {
		s.mu.Unlock()
		return
	}
	s.stopped = true
	cancel, done := s.cancel, s.done
	s.mu.Unlock()

	s.emit("stopping")
	cancel()
	<-done
}

// Restart is a Stop then a Start, which is what the button of that name does.
func (s *Supervisor) Restart(onExit func(error)) error {
	s.Stop()
	return s.Start(onExit)
}

/*
StartTestRoom serves the multiworld of one and repoints the bridge at it, when
the settings ask for test mode. It returns nil otherwise.

The room's address replaces whatever the player set: a test run that quietly
dialled a real room would send checks to somebody's actual game.

Shared rather than a method, because the window is not the only way in. The
console flow, which is the whole of the Linux launcher, had no test room of its
own: TF2AP_TEST_MODE=1 set the flag, nothing read it out here, and the bridge
spent the evening dialling archipelago.gg on port zero.
*/
func StartTestRoom(
	ctx context.Context, s settings.Settings, cfg *config.Config, emit func(string),
) (*fakeroom.Room, error) {
	if !s.TestMode {
		return nil, nil //nolint:nilnil // no room and no error is the normal case
	}
	if _, err := settings.CheckRunSelection(s); err != nil {
		return nil, err
	}
	if emit == nil {
		emit = func(string) {}
	}
	missions := testModeMissions(s)
	var modifiers map[string][]fakeroom.MissionModifier
	if s.MvmMissionModifiers {
		modifiers = fakeroom.DrawMissionModifiers(missions, s.MvmModifierMin, s.MvmModifierMax)
	}
	room, address, err := fakeroom.Start(ctx, fakeroom.Options{
		SlotName:         s.APSlotName,
		Missions:         missions,
		UnlockMissions:   true,
		Goal:             s.MvmGoal,
		StartClass:       s.MvmStartClass,
		DeathLink:        s.MvmDeathLink,
		MissionModifiers: modifiers,
		Traps:            settings.TrapKeys(s),
		Log:              emit,
	})
	if err != nil {
		return nil, err
	}
	cfg.ArchipelagoURL = address
	return room, nil
}

// testModeMissions is every mission the settings leave eligible, rather than
// the smaller random draw a generated multiworld uses. Test mode is the place
// to try the selected maps and switch between them before committing to a
// seed, so MvmMissionCount does not narrow this list.
func testModeMissions(s settings.Settings) []string {
	floor, _ := gamedata.DifficultyByKey(s.MvmDifficulty)
	var missions []string
	for _, mission := range settings.MissionPool(s).Missions() {
		if mission.Difficulty >= floor {
			missions = append(missions, mission.PopFile)
		}
	}
	if at := slices.Index(missions, s.MvmStartMission); at > 0 {
		missions = slices.Insert(slices.Delete(slices.Clone(missions), at, at+1), 0, s.MvmStartMission)
	}
	return missions
}

// announceRelease says once, off the start path, when a newer launcher is out.
func (s *Supervisor) announceRelease() {
	s.releaseOnce.Do(func() {
		go func() {
			if line := (release.Check{Current: assets.LauncherVersion}).Notice(context.Background()); line != "" {
				s.emit(line)
			}
		}()
	})
}

func (s *Supervisor) emit(text string) {
	s.sink(Line{At: time.Now(), Source: "launcher", Text: text})
}

// bridgeLogger routes the bridge's own log through the sink, so the window
// shows one stream rather than sending half of it to a console nobody sees.
func (s *Supervisor) bridgeLogger() *slog.Logger {
	if s.logger != nil {
		return s.logger
	}
	return slog.New(slog.NewTextHandler(&sinkWriter{sink: s.sink, source: "bridge"}, nil))
}

func wrapExit(what string, err error) error {
	if err == nil {
		return fmt.Errorf("%s stopped", what)
	}
	if note := crashNote(err); note != "" {
		return fmt.Errorf("%s CRASHED: %w (%s)", what, err, note)
	}
	if note := stopNote(err); note != "" {
		return fmt.Errorf("%s stopped: %w (%s)", what, err, note)
	}
	return fmt.Errorf("%s stopped: %w", what, err)
}

/* crashNote names the exit statuses that mean the process died rather than
 * returned, and says so in words a player can repeat.
 *
 * It exists because "game server stopped: exit status 0xc0000005" reads like
 * every other stop. A crash was reported for weeks as "bridge stopping", which
 * is the launcher's own orderly shutdown printed on the way out: the last line
 * a player sees is the one they report, and it named the component that had not
 * failed. A crash has to outrank the shutdown noise around it.
 */
func crashNote(err error) string {
	var exit *exec.ExitError
	if !errors.As(err, &exit) {
		return ""
	}
	// A signal is a Unix crash: SIGSEGV, SIGABRT, SIGBUS and the rest arrive
	// this way rather than as an exit code.
	if status, ok := exit.Sys().(syscall.WaitStatus); ok && status.Signaled() {
		return "killed by " + status.Signal().String() + ", so this is a crash and not a stop"
	}
	code := exit.ExitCode()
	if code < 0 {
		return ""
	}
	if note, crash := exitStatusNote(uint32(code)); crash {
		return note
	}
	return ""
}

/* stopNote explains the one exit status that carries the marks of a crash
 * and is not one.
 *
 * 0xc000013a is STATUS_CONTROL_C_EXIT. It has the top two bits every
 * exception has, but Windows writes it itself when a console control event
 * ends a program: Ctrl+C, Ctrl+Break, or the console the program reads from
 * closing. srcds reads the hidden console this program allocates (see
 * winproc.ConsoleStdin), so whatever ends that console ends the server, which
 * never faulted. It leaves no minidump, and "CRASHED ... an unhandled
 * exception" sent the reader after one that was never written.
 */
func stopNote(err error) string {
	var exit *exec.ExitError
	if !errors.As(err, &exit) || exit.ExitCode() < 0 {
		return ""
	}
	if note, crash := exitStatusNote(uint32(exit.ExitCode())); !crash {
		return note
	}
	return ""
}

// statusControlCExit is STATUS_CONTROL_C_EXIT; see stopNote.
const statusControlCExit = 0xC000013A

// exitStatusNote words a Windows exit status and says whether it is a crash.
// It takes the bare number so a test can try statuses that nothing on a Linux
// test machine can exit with.
func exitStatusNote(code uint32) (note string, crash bool) {
	if code == statusControlCExit {
		return "ended by Ctrl+C or by its console closing, so this is a stop and not a crash", false
	}
	// Windows reports an unhandled exception as the NTSTATUS itself, and every
	// one of those has the top two bits set. 0xc0000005 is the access
	// violation the game dies with most often.
	if code&0xC0000000 == 0xC0000000 {
		if name := ntStatusNames[code]; name != "" {
			return name + ", so this is a crash and not a stop", true
		}
		return "an unhandled exception, so this is a crash and not a stop", true
	}
	return "", false
}

// ntStatusNames covers the handful worth naming. Anything else still reports as
// a crash, just without the word for it.
var ntStatusNames = map[uint32]string{
	0xC0000005: "access violation",
	0xC0000006: "in-page error",
	0xC000001D: "illegal instruction",
	0xC0000025: "unrecoverable exception",
	0xC0000094: "integer divide by zero",
	0xC00000FD: "stack overflow",
	0xC0000409: "stack buffer overrun",
	0xC0000374: "corrupted heap",
}

// sinkWriter turns a stream of bytes into whole lines for the sink.
type sinkWriter struct {
	sink   Sink
	source string
	buf    []byte
}

func (w *sinkWriter) Write(p []byte) (int, error) {
	w.buf = append(w.buf, p...)
	for {
		i := bytes.IndexByte(w.buf, '\n')
		if i < 0 {
			break
		}
		line := string(bytes.TrimRight(w.buf[:i], "\r"))
		w.buf = w.buf[i+1:]
		if line != "" {
			w.sink(Line{At: time.Now(), Source: w.source, Text: line})
		}
	}
	return len(p), nil
}
