import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { Observable, catchError, map, of } from 'rxjs';

import { SlotRow } from './types';

/** The room's slot data, or why archipelago.gg did not send it. */
export interface SlotDataAnswer {
  readonly rows: readonly SlotRow[];
  readonly failure?: string;
}

// archipelago.gg answers this with every slot's data at once, and one game
// whose data it cannot encode fails the answer for the whole room
// (ArchipelagoMW/Archipelago#5825). The rest of the room's public data does
// not depend on it, so a failure here leaves a partial view rather than none.
export function fetchSlotData(
  http: HttpClient,
  host: string,
  tracker: string,
): Observable<SlotDataAnswer> {
  return http.get<readonly SlotRow[]>(`${host}/api/slot_data_tracker/${tracker}`).pipe(
    map((rows) => ({ rows })),
    catchError((error: HttpErrorResponse) =>
      of({ rows: [], failure: error.status > 0 ? `HTTP ${error.status}` : 'no answer' }),
    ),
  );
}
