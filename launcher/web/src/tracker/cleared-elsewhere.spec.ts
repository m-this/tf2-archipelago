import { provideHttpClient } from '@angular/common/http';
import { TestBed } from '@angular/core/testing';

import { buildView } from './model';
import { sampleSource } from './sample';
import { Tracker } from './tracker';
import { TrackerSource } from './types';

// The sample's final boss is Broken Parts, whose checks the sample leaves open:
// waves 1 to 7 are 7442003101 to 7442003107, and its clear is 7442003199.
const finalWave = 7_442_003_107;
const clear = 7_442_003_199;

function withChecks(...extra: number[]): TrackerSource {
  const source = sampleSource('https://archipelago.gg');
  return {
    ...source,
    checks: source.checks.map((row) => ({ ...row, locations: [...row.locations, ...extra] })),
  };
}

describe('a clear another world collected', () => {
  it('reads as cleared elsewhere, and counts toward nothing', () => {
    const view = buildView(withChecks(clear), 1);
    const boss = view.missions.find((mission) => mission.name === 'Broken Parts');

    expect(boss?.state).toBe('clearedElsewhere');
    expect(boss?.progress).toBe(1);
    expect(view.completed).toBe(1);
    expect(view.goalPercent).toBe(0);
  });

  it('counts once the final wave is in, whatever wave the team started from', () => {
    const view = buildView(withChecks(finalWave, clear), 1);
    const boss = view.missions.find((mission) => mission.name === 'Broken Parts');

    expect(boss?.state).toBe('complete');
    expect(view.completed).toBe(2);
    expect(view.goalPercent).toBe(100);
  });

  it("counts as the team's when the mission has no final wave check, and logs it", () => {
    const error = vi.spyOn(console, 'error').mockImplementation(() => undefined);
    onTestFinished(() => error.mockRestore());
    const waveless = {
      pop_file: 'mvm_waveless',
      name: 'Waveless',
      difficulty: 'normal',
      locations: [{ id: 1, name: 'Waveless Complete', kind: 'mission_cleared' }],
    };
    const view = buildView({ ...withChecks(1), catalog: [waveless] }, 1);

    expect(view.missions[0]?.state).toBe('complete');
    expect(view.completed).toBe(1);
    expect(error).toHaveBeenCalledOnce();
    expect(error).toHaveBeenCalledWith(expect.stringContaining('Waveless'));
  });

  it('says so on the card', () => {
    // The spec files share one window, so clear the address another spec left.
    history.replaceState(null, '', location.pathname);
    TestBed.configureTestingModule({ imports: [Tracker], providers: [provideHttpClient()] });
    const fixture = TestBed.createComponent(Tracker);
    fixture.componentInstance.source.set(withChecks(clear));
    fixture.componentInstance.player.set(1);
    fixture.detectChanges();
    const element = fixture.nativeElement as HTMLElement;
    const card = element.querySelector('.mission.cleared-elsewhere');

    expect(card?.querySelector('h3')?.textContent).toBe('Broken Parts');
    expect(card?.querySelector('.mission-state strong')?.textContent?.trim()).toBe(
      'Cleared elsewhere',
    );
    expect(card?.classList.contains('locked')).toBe(true);
    expect(element.querySelectorAll('.mission.cleared-elsewhere')).toHaveLength(1);
  });
});
