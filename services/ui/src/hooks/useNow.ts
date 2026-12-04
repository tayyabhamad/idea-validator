import { useSyncExternalStore } from 'react';

// One shared clock that ticks once a second while any component listens.
let current = Date.now();
let timer: ReturnType<typeof setInterval> | null = null;
const listeners = new Set<() => void>();

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  if (timer === null) {
    current = Date.now();
    timer = setInterval(() => {
      current = Date.now();
      listeners.forEach((item) => item());
    }, 1000);
  }
  return () => {
    listeners.delete(listener);
    if (listeners.size === 0 && timer !== null) {
      clearInterval(timer);
      timer = null;
    }
  };
}

function idle(): () => void {
  return () => undefined;
}

/** The time in milliseconds, updated every second while `active` is true. */
export function useNow(active: boolean): number {
  return useSyncExternalStore(active ? subscribe : idle, () => current);
}
