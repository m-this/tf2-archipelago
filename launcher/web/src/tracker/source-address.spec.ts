import { parseSource } from './source-address';

describe('a pasted address', () => {
  it('says what to paste instead of the address games connect to', () => {
    for (const address of [
      'archipelago.gg:56138',
      'localhost:38281',
      '192.168.1.5:38281',
      'wss://archipelago.gg:56138',
      'https://archipelago.gg:56138/',
    ]) {
      expect(() => parseSource(address)).toThrow('the address games connect to');
    }
  });

  it('takes a room or tracker link pasted without https://', () => {
    expect(parseSource('archipelago.gg/room/room_123')).toEqual({
      host: 'https://archipelago.gg',
      kind: 'room',
      id: 'room_123',
    });
    expect(parseSource('archipelago.gg/tracker/track-1/0/7')).toEqual({
      host: 'https://archipelago.gg',
      kind: 'tracker',
      id: 'track-1',
      player: 7,
    });
  });

  it('still reads a compact id, and still turns down what is none', () => {
    expect(parseSource('compact_id').kind).toBe('unknown');
    expect(() => parseSource('not an id')).toThrow('Archipelago ID');
    expect(() => parseSource('https://archipelago.gg/')).toThrow('room or tracker URL');
  });
});
