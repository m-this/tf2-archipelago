import { Mission, MissionView, Objective } from './types';

/* A mission's state, read off the checks the room holds and whether the team
 * needs a ticket for it.
 *
 * Another world's !collect sends every check it still holds, so the room can
 * hold a mission's clear that the team never played. The launcher tells the
 * two apart from what its own server played, and the bridge counts the goal
 * the same way. The public data does not say who made a check. But the team's
 * own clear always comes with the final wave's check, and a collect sends that
 * one too only when the final wave also held an item for the collecting world.
 */
export function clearState(
  mission: Mission,
  clear: Objective | undefined,
  checked: ReadonlySet<number>,
  locked: boolean,
): MissionView['state'] {
  if (clear === undefined || !checked.has(clear.id)) {
    return locked ? 'locked' : 'available';
  }
  const finalWave = mission.locations
    .filter((location) => location.kind === 'wave_cleared')
    .reduce<Objective | undefined>(
      (last, location) => ((location.wave ?? 0) > (last?.wave ?? 0) ? location : last),
      undefined,
    );
  // missions.json exports no mission without a check for its final wave, and
  // the public data cannot say who made the clear, so it counts as the team's.
  if (finalWave === undefined) {
    console.error(
      `${mission.name} has no check for its final wave, so its clear counts as the team's.`,
    );
    return 'complete';
  }
  return checked.has(finalWave.id) ? 'complete' : 'clearedElsewhere';
}

export const stateLabels: Readonly<Record<MissionView['state'], string>> = {
  complete: 'Complete',
  clearedElsewhere: 'Cleared elsewhere',
  locked: 'Ticket needed',
  available: 'Available',
};
