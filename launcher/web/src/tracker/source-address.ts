export const defaultHost = 'https://archipelago.gg';

export interface RoomStatus {
  readonly tracker?: string;
  readonly players?: readonly (readonly string[])[];
}

export interface ParsedSource {
  readonly host: string;
  readonly kind: 'room' | 'tracker' | 'unknown';
  readonly id: string;
  readonly player?: number;
}

export interface ResolvedSource extends Omit<ParsedSource, 'kind'> {
  readonly kind: 'room' | 'tracker';
  readonly tracker: string;
  readonly room?: RoomStatus;
}

/* The launcher shows the address games connect to, so people paste it.
 * It names a server, which has no tracker of its own.
 */
const serverAddress = /^((wss?|https?):\/\/)?[\w.-]+:\d+\/?$/i;
const serverAddressMessage =
  'That is the address games connect to. Paste the room page link from archipelago.gg, ' +
  'which starts https://archipelago.gg/room/. A server run from the Archipelago Launcher ' +
  'has no room page for this tracker to read.';

const bareLink = /^[\w.-]+(:\d+)?\/(room|tracker)\//i;

export function parseSource(input: string): ParsedSource {
  const pasted = input.trim();
  if (pasted.length === 0) throw new Error('Paste a room or tracker link first.');
  if (serverAddress.test(pasted)) throw new Error(serverAddressMessage);
  const raw = bareLink.test(pasted) ? `https://${pasted}` : pasted;
  if (!/^https?:\/\//i.test(raw)) {
    return { host: defaultHost, kind: 'unknown', id: compactId(raw) };
  }
  const url = new URL(raw);
  const parts = url.pathname.split('/').filter(Boolean);
  const roomAt = parts.indexOf('room');
  const trackerAt = parts.indexOf('tracker');
  if (roomAt >= 0 && parts[roomAt + 1] !== undefined) {
    return { host: url.origin, kind: 'room', id: compactId(parts[roomAt + 1]) };
  }
  if (trackerAt >= 0 && parts[trackerAt + 1] !== undefined) {
    const player = Number(parts[trackerAt + 3]);
    return {
      host: url.origin,
      kind: 'tracker',
      id: compactId(parts[trackerAt + 1]),
      ...(Number.isFinite(player) && player > 0 ? { player } : {}),
    };
  }
  throw new Error('Use an Archipelago room or tracker URL.');
}

export function compactId(value: string): string {
  const id = value.trim();
  if (!/^[A-Za-z0-9_-]+$/.test(id)) {
    throw new Error('That does not look like an Archipelago ID.');
  }
  return id;
}
