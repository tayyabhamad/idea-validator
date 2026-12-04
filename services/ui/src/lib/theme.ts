// Light and dark theme. The choice is kept in localStorage; "system" follows the operating system.
// The colours themselves are in styles/tokens.css, which reads `color-scheme` on the root element.

export type ThemeChoice = 'system' | 'light' | 'dark';

const KEY = 'iv.theme';
const listeners = new Set<() => void>();

function stored(): ThemeChoice {
  try {
    const value = window.localStorage.getItem(KEY);
    return value === 'light' || value === 'dark' ? value : 'system';
  } catch {
    return 'system'; // storage can be unavailable (private mode)
  }
}

let choice: ThemeChoice = stored();

function systemPrefersDark(): boolean {
  return typeof window.matchMedia === 'function' && window.matchMedia('(prefers-color-scheme: dark)').matches;
}

/** The theme on screen right now. */
export function effectiveTheme(value: ThemeChoice = choice): 'light' | 'dark' {
  if (value === 'system') return systemPrefersDark() ? 'dark' : 'light';
  return value;
}

/** Write the choice to the root element. Without the attribute the stylesheet follows the system. */
export function applyTheme(value: ThemeChoice = choice): void {
  const root = document.documentElement;
  if (value === 'system') root.removeAttribute('data-theme');
  else root.setAttribute('data-theme', value);
}

export function getTheme(): ThemeChoice {
  return choice;
}

export function setTheme(next: ThemeChoice): void {
  choice = next;
  try {
    if (next === 'system') window.localStorage.removeItem(KEY);
    else window.localStorage.setItem(KEY, next);
  } catch {
    // The choice still holds for this page.
  }
  applyTheme(next);
  listeners.forEach((listener) => listener());
}

export function subscribeTheme(listener: () => void): () => void {
  listeners.add(listener);
  // A system change matters only while the choice is "system", but re-rendering is harmless.
  const media = typeof window.matchMedia === 'function' ? window.matchMedia('(prefers-color-scheme: dark)') : null;
  media?.addEventListener('change', listener);
  return () => {
    listeners.delete(listener);
    media?.removeEventListener('change', listener);
  };
}
