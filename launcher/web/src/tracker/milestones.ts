import { HttpClient } from '@angular/common/http';
import { Observable, catchError, map, of } from 'rxjs';

import { Milestone, TrackerSource } from './types';

export type MilestoneList = readonly Milestone[];

export interface MilestoneStep {
  readonly id: number;
  readonly name: string;
  readonly threshold: number;
  readonly checked: boolean;
}

export interface MilestoneTrack {
  readonly kind: string;
  readonly label: string;
  readonly steps: readonly MilestoneStep[];
}

const labels: Readonly<Record<string, string>> = {
  tally_robots: 'Robots destroyed',
  tally_giants: 'Giants killed',
  tally_tanks: 'Tanks destroyed',
};

// meta.json is where the export keeps the milestones. A page without it still
// has every mission, so it shows no milestones rather than no tracker.
export function fetchMilestones(http: HttpClient, base: string): Observable<MilestoneList> {
  return http.get<{ readonly milestones?: MilestoneList }>(`${base}/meta.json`).pipe(
    map((meta) => meta.milestones ?? []),
    catchError(() => of([])),
  );
}

/* The milestone checks belong to no mission: the run as a whole earns them,
 * from the robots, giants and tanks its server counts. A run holds them when
 * its slot data says milestone_checks, and slot data without that key shows
 * them once one of them is checked.
 */
export function milestonesFor(
  source: TrackerSource,
  player: number,
  checked: ReadonlySet<number>,
): readonly MilestoneTrack[] {
  const all = source.milestones ?? [];
  const slotData =
    source.demoSlotData ?? source.slots.find((row) => Number(row.player) === player)?.slot_data;
  const held =
    slotData?.milestone_checks === true || all.some((milestone) => checked.has(milestone.id));
  if (!held) return [];
  const tracks = new Map<string, MilestoneStep[]>();
  for (const milestone of all) {
    const steps = tracks.get(milestone.kind) ?? [];
    const { id, name, threshold } = milestone;
    steps.push({ id, name, threshold, checked: checked.has(id) });
    tracks.set(milestone.kind, steps);
  }
  return [...tracks.entries()].map(([kind, steps]) => ({
    kind,
    label: labels[kind] ?? kind,
    steps: steps.toSorted((left, right) => left.threshold - right.threshold),
  }));
}
