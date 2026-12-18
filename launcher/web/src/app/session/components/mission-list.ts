import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { Subject, exhaustMap } from 'rxjs';

import { LauncherCommands } from '@app/server/launcher-commands';
import { LauncherStore } from '@app/server/launcher-store';
import { EmptyState } from '@app/ui/empty-state';
import { MissionRow, MissionTone, MissionsTable } from '@app/ui/missions-table';
import { Goal, SessionMission } from '@gen/tf2ap/launcher/v1/launcher_pb';

// What a state means, and the order the table sorts them in: what you can play
// now first, what you have done last.
const states: Record<string, number> = { unlocked: 0, locked: 1, elsewhere: 2, played: 3 };

/**
 * The run's missions and what has happened to each.
 *
 * Played and cleared are not the same thing. Another world's !collect sends
 * every check it still holds, so the room can hold a mission's check that this
 * server never played, and a table saying only "cleared" would tell a player
 * they had finished a mission they had never loaded.
 */
@Component({
  selector: 'app-mission-list',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [EmptyState, MissionsTable],
  templateUrl: './mission-list.html',
  styleUrl: './mission-list.scss',
})
export class MissionList {
  private readonly store = inject(LauncherStore);
  private readonly commands = inject(LauncherCommands);

  readonly running = computed(() => this.store.running());

  /** The rows in state order, which is what the table keeps for the State column. */
  readonly rows = computed<MissionRow[]>(() => {
    const playing = this.store.mission();
    const running = this.running();
    const boss = this.finalBoss();
    return this.store
      .missions()
      .map((mission) => ({ mission, ...describe(mission) }))
      .toSorted(
        (left, right) =>
          left.order - right.order || left.mission.name.localeCompare(right.mission.name),
      )
      .map(({ mission, state, tone }) => ({
        key: mission.popFile,
        name: mission.name,
        map: mission.map,
        tier: mission.tier,
        source: mission.source,
        waves: mission.waves,
        loadout: mission.loadout,
        goal: mission.popFile === boss ? 'Final boss' : '',
        modifiers: mission.modifiers,
        status: state,
        tone,
        badge: false,
        mods: '',
        on: mission.unlocked,
        disabled: false,
        dim: !mission.unlocked,
        playing: mission.popFile === playing,
        play: mission.unlocked && running ? (mission.played ? 'Replay' : 'Play') : '',
        // Every wave of the mission, so a team can go straight to the one they
        // want. Offered only where it would do something: the mission has to
        // be playable now and the server up.
        waveChoices:
          mission.unlocked && running && mission.waves > 1
            ? Array.from({ length: mission.waves }, (_, index) => index + 1)
            : [],
        // On the wave they got to, which is the one they came back for.
        waveStart: Math.min(mission.waveReached + 1, Math.max(mission.waves, 1)),
      }));
  });

  /** The final boss's pop file, or empty when the run is won some other way. */
  private readonly finalBoss = computed(() => {
    const health = this.store.health();
    return health?.goal === Goal.FINAL_BOSS ? health.goalMission : '';
  });

  /* How the run is won, in one line.
   *
   * Players asked which mission was the goal, and nobody in the channel could
   * say (apw-q2u). The seed's slot data names it and the bridge reads it. A
   * missionsanity run counts the missions this server played, as the bridge's
   * own goal check does, so a clear another world collected counts here as
   * little as it counts there.
   */
  readonly goalLine = computed(() => {
    const health = this.store.health();
    if (health === undefined || health.goal === Goal.UNSPECIFIED) {
      return '';
    }
    if (health.goalSent) {
      return 'Goal reached, and the multiworld has been told.';
    }
    const missions = this.store.missions();
    if (health.goal === Goal.FINAL_BOSS) {
      const boss = missions.find((mission) => mission.popFile === health.goalMission);
      return `Goal: clear ${boss?.name ?? health.goalMission}, the final boss.`;
    }
    if (health.goal === Goal.MISSIONSANITY) {
      const played = missions.filter((mission) => mission.played).length;
      return `Goal: clear ${health.missionsanityTarget} missions in any order. ${played} so far.`;
    }
    return '';
  });

  /** What the multiworld has to do with this list, in one line. */
  readonly multiworldLine = computed(() => {
    const missions = this.store.missions();
    if (missions.length === 0) {
      return '';
    }
    const unlocked = missions.filter((mission) => mission.unlocked).length;
    const played = missions.filter((mission) => mission.played).length;
    return `${unlocked} of ${missions.length} unlocked, ${played} played`;
  });

  /** Why the list is empty, when the launcher knows: the bridge is down or it could not join the room. */
  readonly emptyReason = computed(() => {
    const unreachable = this.store.sessionError();
    if (unreachable !== '') {
      return `The launcher cannot reach the bridge: ${unreachable}`;
    }
    const refused = this.store.health()?.lastError ?? '';
    return refused === '' ? '' : `Not on the multiworld: ${refused}`;
  });

  readonly switchHint = computed(() => {
    if (!this.running()) {
      return 'Start the server to load a mission.';
    }
    const play =
      'Play next loads the mission on the running server. Anyone on it is sent to the new map.';
    if (!this.rows().some((row) => row.waveChoices.length > 0)) {
      return play;
    }
    return (
      play + ' Choose a wave, then Play or Replay starts it there with the money for earlier waves.'
    );
  });

  readonly choose = new Subject<{ key: string; wave: number }>();

  constructor() {
    this.choose
      .pipe(
        exhaustMap((asked) =>
          asked.wave > 1
            ? this.commands.resumeMission(asked.key, asked.wave)
            : this.commands.setMission(asked.key),
        ),
        takeUntilDestroyed(),
      )
      .subscribe();
  }
}

function describe(mission: SessionMission): { state: string; tone: MissionTone; order: number } {
  if (mission.played) {
    return { state: 'played', tone: 'good', order: states['played'] };
  }
  if (mission.cleared) {
    return { state: 'cleared elsewhere', tone: 'info', order: states['elsewhere'] };
  }
  if (mission.unlocked) {
    return { state: 'unlocked', tone: 'accent', order: states['unlocked'] };
  }
  return { state: 'locked', tone: 'neutral', order: states['locked'] };
}
