import { Mission, MissionView, Objective } from './types';

/* Whether the team cleared a mission, read off the checks the room holds.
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
): Pick<MissionView, 'complete' | 'clearedElsewhere'> {
  if (clear === undefined || !checked.has(clear.id)) {
    return { complete: false, clearedElsewhere: false };
  }
  const finalWave = mission.locations
    .filter((location) => location.kind === 'wave_cleared')
    .reduce<Objective | undefined>(
      (last, location) => ((location.wave ?? 0) > (last?.wave ?? 0) ? location : last),
      undefined,
    );
  const complete = finalWave === undefined || checked.has(finalWave.id);
  return { complete, clearedElsewhere: !complete };
}
