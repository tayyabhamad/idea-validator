import { useSyncExternalStore } from 'react';

import { effectiveTheme, getTheme, setTheme, subscribeTheme } from '../lib/theme';
import type { ThemeChoice } from '../lib/theme';

function snapshot(): string {
  return `${getTheme()}:${effectiveTheme()}`;
}

/** The theme choice, the theme it resolves to, and a setter. Re-renders when either changes. */
export function useTheme(): { choice: ThemeChoice; effective: 'light' | 'dark'; setChoice: (next: ThemeChoice) => void } {
  const [choice, effective] = useSyncExternalStore(subscribeTheme, snapshot).split(':') as [ThemeChoice, 'light' | 'dark'];
  return { choice, effective, setChoice: setTheme };
}
