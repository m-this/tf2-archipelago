import { mercenaries } from '@app/ui/tf2-art';

import { displayItemName } from './presentation';
import { SlotData, TrackerSource, TrackerView } from './types';

export const ticketPrefix = 'Mission Ticket: ';

const unknownGoal: Pick<TrackerView, 'goalTitle' | 'goalDescription' | 'goalPercent'> = {
  goalTitle: 'Goal unknown',
  goalDescription: 'The goal is in the slot data, which archipelago.gg did not send.',
  goalPercent: 0,
};

type PartialRoom = typeof unknownGoal & Pick<TrackerView, 'oldInventory' | 'slotDataFailure'>;

/** Overrides for a view built from the public data alone, or none when the slot data came. */
export function partialView(failure: string | undefined): Partial<PartialRoom> {
  return failure === undefined
    ? {}
    : { ...unknownGoal, oldInventory: false, slotDataFailure: failure };
}

export function rowFor<T extends { readonly player: number }>(
  rows: readonly T[],
  player: number,
): T | undefined {
  return rows.find((row) => Number(row.player) === player);
}

export function checkedFor(source: TrackerSource, player: number): ReadonlySet<number> {
  return new Set(rowFor(source.checks, player)?.locations ?? []);
}

export function receivedNames(source: TrackerSource, player: number): Map<string, number> {
  const names = new Map<string, number>();
  for (const item of rowFor(source.received, player)?.items ?? []) {
    const id = Number('item' in item ? item.item : item[0]);
    const name = displayItemName(source.itemNames.get(id) ?? `Unknown item ${id}`);
    names.set(name, (names.get(name) ?? 0) + 1);
  }
  return names;
}

/** The slot data the seed wrote, or what the public data implies when archipelago.gg sent none. */
export function slotDataFor(source: TrackerSource, player: number): SlotData {
  if (source.slotDataFailure !== undefined) {
    return publicSlotData(source, player);
  }
  return source.demoSlotData ?? rowFor(source.slots, player)?.slot_data ?? {};
}

/* What the public tracker data still says when archipelago.gg sent no slot
 * data. The run's mission list, goal, modifiers and starting items exist only
 * in the slot data. So the missions here are the ones with a ticket or a
 * check, and an option counts as on once a received item or a check shows it.
 */
function publicSlotData(source: TrackerSource, player: number): SlotData {
  const checked = checkedFor(source, player);
  const received = [...receivedNames(source, player).keys()];
  const tickets = new Set(
    received
      .filter((name) => name.startsWith(ticketPrefix))
      .map((name) => name.slice(ticketPrefix.length)),
  );
  const missions = source.catalog.filter(
    (mission) =>
      tickets.has(mission.name) || mission.locations.some((location) => checked.has(location.id)),
  );
  const done = missions
    .flatMap((mission) => mission.locations)
    .filter((location) => checked.has(location.id));
  const named = received.some((name) =>
    mercenaries.some((merc) => name.startsWith(`${merc} `) && name.endsWith(' Slot')),
  );
  const progressive = received.some((name) =>
    mercenaries.some((merc) => name === `Progressive Weapon Slot: ${merc}`),
  );
  return {
    missions: missions.map((mission) => mission.pop_file),
    victory_caches: done.some((location) => location.cache !== undefined),
    giantsanity: done.some(
      (location) => location.kind === 'giant_killed' && location.index !== undefined,
    ),
    tanksanity: done.some(
      (location) => location.kind === 'tank_destroyed' && location.index !== undefined,
    ),
    class_weapon_slots: named || progressive,
    class_weapon_slots_any_order: named,
  };
}
