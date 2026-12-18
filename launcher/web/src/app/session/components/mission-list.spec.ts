import { TestBed } from '@angular/core/testing';
import { MessageInitShape, create } from '@bufbuild/protobuf';
import { Subject } from 'rxjs';
import { beforeEach, describe, expect, it } from 'vitest';

import { Frame, LauncherStream } from '@app/server/launcher-stream';
import { MissionList } from '@app/session/components/mission-list';
import { Goal, SessionHealthSchema, SnapshotSchema } from '@gen/tf2ap/launcher/v1/launcher_pb';
import { StreamMessageSchema } from '@gen/tf2ap/launcher/v1/stream_pb';

/**
 * With no missions the page says why when the launcher knows: the bridge did
 * not answer, or it could not get onto the room. Otherwise it keeps the
 * generic line.
 */
describe('the Missions empty state', () => {
  let frames: Subject<Frame>;

  function snapshot(over: Parameters<typeof create<typeof SnapshotSchema>>[1]): void {
    frames.next(
      create(StreamMessageSchema, {
        body: { case: 'snapshot', value: create(SnapshotSchema, over) },
      }),
    );
  }

  function render(over: Parameters<typeof create<typeof SnapshotSchema>>[1]): string {
    const fixture = TestBed.createComponent(MissionList);
    fixture.detectChanges();
    snapshot(over);
    fixture.detectChanges();
    return (fixture.nativeElement as HTMLElement).textContent;
  }

  beforeEach(() => {
    frames = new Subject<Frame>();
    TestBed.configureTestingModule({
      providers: [{ provide: LauncherStream, useValue: { frames: () => frames } }],
    });
  });

  it('keeps the generic line when there is no error', () => {
    const text = render({ session: { health: { lastError: '' } } });
    expect(text).toContain('No missions yet.');
    expect(text).not.toContain('Not on the multiworld');
  });

  it('shows the reason the bridge is not on the room', () => {
    const text = render({
      session: { health: { lastError: 'slot "guebor" refused: invalid slot' } },
    });
    expect(text).toContain('Not on the multiworld: slot "guebor" refused: invalid slot');
    expect(text).not.toContain('No missions yet.');
  });

  it('shows that the bridge is not answering', () => {
    expect(render({ sessionError: 'connection refused' })).toContain(
      'The launcher cannot reach the bridge: connection refused',
    );
  });
});

/**
 * Players asked which mission was the goal, and nobody in the channel could
 * say (apw-q2u). The list says how the run is won, and tags the final boss.
 */
describe('the run goal', () => {
  let frames: Subject<Frame>;

  const missions = [
    { popFile: 'mvm_decoy', name: "Doe's Drill", waves: 8, unlocked: true, played: true },
    { popFile: 'mvm_coaltown_advanced', name: 'Ctrl+Alt+Destruction', waves: 7, cleared: true },
    { popFile: 'mvm_bigrock_advanced1', name: 'Broken Parts', waves: 7 },
  ];

  function render(health: MessageInitShape<typeof SessionHealthSchema>): HTMLElement {
    const fixture = TestBed.createComponent(MissionList);
    fixture.detectChanges();
    frames.next(
      create(StreamMessageSchema, {
        body: {
          case: 'snapshot',
          value: create(SnapshotSchema, { session: { health, missions } }),
        },
      }),
    );
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  beforeEach(() => {
    frames = new Subject<Frame>();
    TestBed.configureTestingModule({
      providers: [{ provide: LauncherStream, useValue: { frames: () => frames } }],
    });
  });

  it('names the final boss and tags its row', () => {
    const element = render({ goal: Goal.FINAL_BOSS, goalMission: 'mvm_bigrock_advanced1' });

    expect(element.querySelector('.goal-line')?.textContent?.trim()).toBe(
      'Goal: clear Broken Parts, the final boss.',
    );
    const tagged = [...element.querySelectorAll('td.name')].filter((cell) =>
      cell.querySelector('.goal'),
    );
    expect(tagged.map((cell) => cell.textContent?.replace(/\s+/g, ' ').trim())).toEqual([
      'Broken Parts Final boss',
    ]);
  });

  it('counts what this server played toward missionsanity, and no collected clear', () => {
    const element = render({ goal: Goal.MISSIONSANITY, missionsanityTarget: 20 });

    expect(element.querySelector('.goal-line')?.textContent?.trim()).toBe(
      'Goal: clear 20 missions in any order. 1 so far.',
    );
    expect(element.querySelector('td.name .goal')).toBeNull();
  });

  it('says the goal went out once it has', () => {
    const element = render({
      goal: Goal.FINAL_BOSS,
      goalMission: 'mvm_bigrock_advanced1',
      goalSent: true,
    });

    expect(element.querySelector('.goal-line')?.textContent?.trim()).toBe(
      'Goal reached, and the multiworld has been told.',
    );
  });

  it('says nothing about a goal an older bridge does not send', () => {
    expect(render({}).querySelector('.goal-line')).toBeNull();
  });
});
