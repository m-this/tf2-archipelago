package generate

import (
	"context"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
	"time"

	"github.com/m-this/tf2-archipelago/launcher/internal/settings"
)

// fakeGeneratorEnv makes a copy of this test binary act as ArchipelagoGenerate.
const fakeGeneratorEnv = "TF2AP_TEST_FAKE_GENERATOR"

/*
TestMain points FindApp's search at nothing.

The real search ends at the machine's own Archipelago install, and on Windows
that is a literal, C:\ProgramData\Archipelago, which no environment variable
moves. The fake generator used to be a shell script, which Windows does not
take for ArchipelagoGenerate.exe, so FindApp went on to the real install: Run
wrote its seven-byte apworld over the real tf2_mvm.apworld and started the real
generator, and Archipelago's launcher then hung loading a file that is not a
zip. A test that wants the search opts in with lookIn.

The same binary is the fake generator. fakeGenerator copies it into a folder
under the generator's name, and Run starts that copy with fakeGeneratorEnv set.
*/
func TestMain(m *testing.M) {
	if os.Getenv(fakeGeneratorEnv) != "" {
		os.Exit(fakeGenerate(os.Args[1:]))
	}
	candidateDirs = func() []string { return nil }
	os.Exit(m.Run())
}

// lookIn gives FindApp a search of the test's choosing until the test ends.
func lookIn(t *testing.T, search func() []string) {
	t.Helper()
	saved := candidateDirs
	candidateDirs = search
	t.Cleanup(func() { candidateDirs = saved })
}

// fakeGenerate is what the real generator does from this side: it writes an
// archive where it is told to, and prints the line that says so.
func fakeGenerate(args []string) int {
	out := ""
	for i := 0; i+1 < len(args); i++ {
		if args[i] == "--outputpath" {
			out = args[i+1]
		}
	}
	archive := filepath.Join(out, "AP_123.zip")
	if err := os.WriteFile(archive, nil, 0o644); err != nil {
		fmt.Fprintln(os.Stderr, err)
		return 1
	}
	fmt.Println("Creating final archive at " + archive)
	return 0
}

// fakeGenerator makes a folder holding a generator that FindApp accepts and
// Run can start on this platform: this test binary, under the generator's name.
func fakeGenerator(t *testing.T) string {
	t.Helper()
	self, err := os.Executable()
	if err != nil {
		t.Fatalf("cannot find the test binary: %v", err)
	}
	name := "ArchipelagoGenerate"
	if runtime.GOOS == "windows" {
		name += ".exe"
	}
	dir := t.TempDir()
	copyExecutable(t, self, filepath.Join(dir, name))
	t.Setenv(fakeGeneratorEnv, "1")
	return dir
}

func copyExecutable(t *testing.T, from, to string) {
	t.Helper()
	in, err := os.Open(from)
	if err != nil {
		t.Fatal(err)
	}
	defer in.Close()
	out, err := os.OpenFile(to, os.O_CREATE|os.O_WRONLY|os.O_TRUNC, 0o755)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := io.Copy(out, in); err != nil {
		out.Close()
		t.Fatal(err)
	}
	if err := out.Close(); err != nil {
		t.Fatal(err)
	}
}

func TestRunFindsTheAppAndReturnsTheArchive(t *testing.T) {
	appDir := fakeGenerator(t)

	s := settings.Defaults()
	s.InstallRoot = t.TempDir()
	s.APSlotName = "tester"

	var lines []string
	result, err := Run(context.Background(), Options{
		Settings:           s,
		AppDir:             appDir,
		Apworld:            []byte("PK-fake"),
		ArchipelagoVersion: "0.6.7",
		Log:                func(line string) { lines = append(lines, line) },
		Timeout:            30 * time.Second,
	})
	if err != nil {
		t.Fatalf("Run: %v\n%s", err, strings.Join(lines, "\n"))
	}
	if filepath.Base(result.Archive) != "AP_123.zip" {
		t.Errorf("archive is %s", result.Archive)
	}
	if result.AppDir != appDir {
		t.Errorf("app dir is %s, want %s", result.AppDir, appDir)
	}

	// The apworld went where the app looks, and the player file went where
	// the generator was pointed.
	if _, err := os.Stat(filepath.Join(appDir, "custom_worlds", "tf2_mvm.apworld")); err != nil {
		t.Errorf("the apworld was not installed: %v", err)
	}
	yaml, err := os.ReadFile(filepath.Join(s.InstallRoot, "generate", "players", "tf2.yaml"))
	if err != nil {
		t.Fatalf("no player file: %v", err)
	}
	if !strings.Contains(string(yaml), `name: "tester"`) {
		t.Errorf("the player file has the wrong slot:\n%s", yaml)
	}
}

// A file picker hands back the exe, and a shortcut's target is a path to one.
// Both have to work, or the field the player was told to fill does nothing.
func TestFindAppTakesTheExeOrItsFolder(t *testing.T) {
	appDir := fakeGenerator(t)

	for _, given := range []string{appDir, generatorPath(appDir)} {
		found, err := FindApp(given)
		if err != nil {
			t.Fatalf("FindApp(%s): %v", given, err)
		}
		if found != appDir {
			t.Errorf("FindApp(%s) = %s, want %s", given, found, appDir)
		}
	}
}

// The dialog prints this list when it finds nothing, so the given path has to
// be in it and first.
func TestSearchPathLeadsWithWhatThePlayerGave(t *testing.T) {
	// The real list, read and not acted on.
	lookIn(t, systemDirs)
	if got := SearchPath(""); len(got) == 0 {
		t.Fatal("nowhere to look with nothing given")
	}
	elsewhere := filepath.Join("D:", "Games", "Archipelago")
	got := SearchPath(elsewhere)
	if len(got) < 2 || got[0] != elsewhere {
		t.Errorf("SearchPath = %v", got)
	}
}

func TestRunWithoutTheApp(t *testing.T) {
	t.Setenv("HOME", t.TempDir())
	s := settings.Defaults()
	s.InstallRoot = t.TempDir()
	_, err := Run(context.Background(), Options{Settings: s, AppDir: filepath.Join(t.TempDir(), "nowhere")})
	if err == nil || !strings.Contains(err.Error(), "not installed") {
		t.Fatalf("got %v, want the not-installed error", err)
	}
}

// A folder that holds no generator is not the app, whatever its name.
func TestFindAppRefusesAFolderWithoutAGenerator(t *testing.T) {
	t.Setenv("HOME", t.TempDir())
	if _, err := FindApp(t.TempDir()); err == nil {
		t.Fatal("an empty folder passed as the Archipelago app")
	}
}
