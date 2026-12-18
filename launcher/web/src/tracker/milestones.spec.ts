import { HttpClient, HttpErrorResponse, provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';

import { MilestoneList, fetchMilestones, milestonesFor } from './milestones';
import { buildView } from './model';
import { sampleSource } from './sample';
import { Tracker } from './tracker';
import { TrackerSource } from './types';

const hundred = 7_442_999_011;
const tenGiants = 7_442_999_021;
const milestones: MilestoneList = [
  { id: 7_442_999_012, name: '250 Robots Destroyed', kind: 'tally_robots', threshold: 250 },
  { id: hundred, name: '100 Robots Destroyed', kind: 'tally_robots', threshold: 100 },
  { id: tenGiants, name: '10 Giants Killed', kind: 'tally_giants', threshold: 10 },
];

function withMilestones(held: boolean | undefined, ...checked: number[]): TrackerSource {
  const source = sampleSource('https://archipelago.gg');
  return {
    ...source,
    milestones,
    demoSlotData: { ...source.demoSlotData, milestone_checks: held },
    checks: source.checks.map((row) => ({ ...row, locations: [...row.locations, ...checked] })),
  };
}

function tracksOf(source: TrackerSource) {
  return milestonesFor(source, 1, buildView(source, 1).checked);
}

describe('milestones', () => {
  it('draws one row per count, in threshold order', () => {
    expect(tracksOf(withMilestones(true, hundred))).toEqual([
      {
        kind: 'tally_robots',
        label: 'Robots destroyed',
        steps: [
          { id: hundred, name: '100 Robots Destroyed', threshold: 100, checked: true },
          { id: 7_442_999_012, name: '250 Robots Destroyed', threshold: 250, checked: false },
        ],
      },
      {
        kind: 'tally_giants',
        label: 'Giants killed',
        steps: [{ id: tenGiants, name: '10 Giants Killed', threshold: 10, checked: false }],
      },
    ]);
  });

  it('draws none for a seed without milestone checks', () => {
    expect(tracksOf(withMilestones(false))).toEqual([]);
  });

  it('draws them from a check when the slot data does not say', () => {
    expect(tracksOf(withMilestones(undefined, tenGiants))).toHaveLength(2);
    expect(tracksOf(withMilestones(undefined))).toEqual([]);
  });

  it('reads meta.json, goes without a missing one and lets any other failure through', () => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    const http = TestBed.inject(HttpClient);
    const controller = TestBed.inject(HttpTestingController);
    const got: MilestoneList[] = [];
    const failed: number[] = [];
    const watch = {
      next: (list: MilestoneList) => got.push(list),
      error: (error: HttpErrorResponse) => failed.push(error.status),
    };

    fetchMilestones(http, './data').subscribe(watch);
    controller.expectOne('./data/meta.json').flush({ format_version: 8, milestones });
    fetchMilestones(http, './data').subscribe(watch);
    controller.expectOne('./data/meta.json').flush('', { status: 404, statusText: 'Not Found' });
    fetchMilestones(http, './data').subscribe(watch);
    controller.expectOne('./data/meta.json').flush('', { status: 500, statusText: 'Server Error' });
    fetchMilestones(http, './data').subscribe(watch);
    controller.expectOne('./data/meta.json').error(new ProgressEvent('error'));
    controller.verify();

    expect(got).toEqual([milestones, []]);
    expect(failed).toEqual([500, 0]);
  });

  it('shows the panel with the boxes the room holds', () => {
    // The spec files share one jsdom window, so clear the address another spec left.
    history.replaceState(null, '', location.pathname);
    TestBed.configureTestingModule({ imports: [Tracker], providers: [provideHttpClient()] });
    const fixture = TestBed.createComponent(Tracker);
    fixture.componentInstance.source.set(withMilestones(true, hundred));
    fixture.componentInstance.player.set(1);
    fixture.detectChanges();
    const element = fixture.nativeElement as HTMLElement;

    expect(element.querySelectorAll('.milestone-track')).toHaveLength(2);
    const held = [...element.querySelectorAll('.milestone-steps .objective.checked')];
    expect(held.map((box) => box.textContent?.trim())).toEqual(['100']);
    const panel = [...element.querySelectorAll('app-panel')].find((one) =>
      one.textContent?.includes('Robots destroyed'),
    );
    expect(panel?.querySelector('.section-aside')?.textContent?.trim()).toBe('1 / 3');
  });
});
