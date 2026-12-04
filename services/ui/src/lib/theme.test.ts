import { afterEach, describe, expect, it } from 'vitest';

import { applyTheme, effectiveTheme, getTheme, setTheme, subscribeTheme } from './theme';

afterEach(() => {
  setTheme('system');
});

describe('theme', () => {
  it('follows the system until a theme is chosen, and remembers the choice', () => {
    expect(getTheme()).toBe('system');
    expect(document.documentElement).not.toHaveAttribute('data-theme');

    let calls = 0;
    const stop = subscribeTheme(() => {
      calls += 1;
    });
    setTheme('dark');
    expect(getTheme()).toBe('dark');
    expect(effectiveTheme('dark')).toBe('dark');
    expect(localStorage.getItem('iv.theme')).toBe('dark');
    expect(document.documentElement).toHaveAttribute('data-theme', 'dark');
    expect(calls).toBe(1);
    stop();

    setTheme('system');
    expect(localStorage.getItem('iv.theme')).toBeNull();
    applyTheme();
    expect(document.documentElement).not.toHaveAttribute('data-theme');
  });
});
