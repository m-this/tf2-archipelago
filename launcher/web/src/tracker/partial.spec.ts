import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';

import { buildView } from './model';
import { sampleSource } from './sample';
import { Tracker } from './tracker';
import { TrackerSourceClient } from './tracker-source';
import { TrackerSource } from './types';

const game = 'Team Fortress 2 Mann vs Machine';
const host = 'https://archipelago.gg';

/** The sample run as archipelago.gg serves a room whose slot data it cannot send. */
function withoutSlotData(): TrackerSource {
  return {
    ...sampleSource(host),
    mode: 'live',
    demoSlotData: undefined,
    slotDataFailure: 'HTTP 500',
  };
}

describe('a room archipelago.gg sends no slot data for', () => {
  it('still loads, and keeps why the slot data is missing', () => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    const http = TestBed.inject(HttpTestingController);
    let loaded: TrackerSource | undefined;
    TestBed.inject(TrackerSourceClient)
      .load(`${host}/room/room_1`)
      .subscribe((source) => (loaded = source));

    http
      .expectOne(`${host}/api/room_status/room_1`)
      .flush({ tracker: 'track_1', players: [['RED', game]] });
    http.expectOne(`${host}/api/static_tracker/track_1`).flush({
      player_game: [{ player: 1, game }],
      player_locations_total: [{ player: 1, total_locations: 9 }],
      datapackage: { [game]: { checksum: 'f3f00d5' } },
    });
    http
      .expectOne(`${host}/api/slot_data_tracker/track_1`)
      .flush('', { status: 500, statusText: 'Internal Server Error' });
    http
      .expectOne(`${host}/api/tracker/track_1`)
      .flush({ player_items_received: [], player_checks_done: [] });
    http.expectOne('./data/missions.json').flush({ missions: [] });
    http.expectOne('./data/weapon_classes.json').flush({ weapons: [] });
    http.expectOne('./data/class_loadouts.json').flush({ classes: [] });
    // Any other catalogue the page loads beside them. This test is about the
    // slot data, and the datapackage is only asked for once all of them answer.
    http
      .match((request) => request.url.startsWith('./data/'))
      .forEach((request) => request.flush({}));
    http.expectOne(`${host}/api/datapackage/f3f00d5`).flush({ item_name_to_id: {} });
    http.verify();

    expect(loaded?.slotDataFailure).toBe('HTTP 500');
    expect(loaded?.slots).toEqual([]);
    expect(loaded?.names.get(1)).toBe('RED');
  });

  it('builds the board from tickets and checks, and leaves the goal unknown', () => {
    const view = buildView(withoutSlotData(), 1);

    expect(view.slotDataFailure).toBe('HTTP 500');
    // Broken Parts has neither a ticket nor a check, so nothing says it is in the run.
    expect(view.missions.map((mission) => mission.name)).toEqual([
      "Doe's Doom",
      'Mean Machines',
      'Empire Escalation',
    ]);
    expect(view.missions.every((mission) => !mission.locked && !mission.finalBoss)).toBe(true);
    expect(view.goalTitle).toBe('Goal unknown');
    expect(view.goalPercent).toBe(0);
    expect(view.oldInventory).toBe(false);
    expect(view.classWeaponSlots).toBe(true);
  });

  it('counts an option on once a check shows it', () => {
    const mission = {
      pop_file: 'mvm_test',
      name: 'Test',
      difficulty: 'advanced',
      locations: [
        { id: 1, name: 'Test Wave 1 Giant 1', kind: 'giant_killed', wave: 1, index: 1 },
        { id: 2, name: 'Test Wave 1 Tank 1', kind: 'tank_destroyed', wave: 1, index: 1 },
        { id: 3, name: 'Test Victory Cache 1', kind: 'mission_cleared', cache: 1 },
      ],
    };
    const view = buildView(
      { ...withoutSlotData(), catalog: [mission], checks: [{ player: 1, locations: [1] }] },
      1,
    );

    expect(view.missions[0]?.locations.map((location) => location.name)).toEqual([
      'Test Wave 1 Giant 1',
    ]);
  });

  it('reads named weapon slots as slots in any order', () => {
    const source = withoutSlotData();
    const view = buildView(
      {
        ...source,
        itemNames: new Map([
          ...source.itemNames,
          [9_900_001, 'Scout Melee Slot'],
          [9_900_002, 'Class: Scout'],
        ]),
        received: [{ player: 1, items: [[9_900_002], [9_900_001]] }],
      },
      1,
    );

    expect(
      view.classes.find((one) => one.name === 'Scout')?.slots.map((s) => `${s.name}:${s.unlocked}`),
    ).toEqual(['Primary:true', 'Secondary:false', 'Melee:true']);
  });

  it('says on the page what is missing', () => {
    TestBed.configureTestingModule({ imports: [Tracker], providers: [provideHttpClient()] });
    const fixture = TestBed.createComponent(Tracker);
    fixture.componentInstance.source.set(withoutSlotData());
    fixture.componentInstance.player.set(1);
    fixture.detectChanges();
    const element = fixture.nativeElement as HTMLElement;

    expect(element.querySelector('.partial-notice')?.textContent).toContain('HTTP 500');
    expect(element.querySelector('.progress-ring')).toBeNull();
    expect(element.textContent).toContain('Goal unknown');
  });
});
