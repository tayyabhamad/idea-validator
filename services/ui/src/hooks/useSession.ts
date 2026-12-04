import { useSyncExternalStore } from 'react';

import { getSession, subscribeSession } from '../api';
import type { Session } from '../api';

/** The logged-in session, or null. Re-renders when the user logs in, logs out or gets a 401. */
export function useSession(): Session | null {
  return useSyncExternalStore(subscribeSession, getSession);
}
