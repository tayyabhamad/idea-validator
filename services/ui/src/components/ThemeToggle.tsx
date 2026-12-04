import { Monitor, Moon, Sun } from 'lucide-react';

import { useTheme } from '../hooks/useTheme';
import type { ThemeChoice } from '../lib/theme';

/** One button that switches between the light and the dark theme. */
export function ThemeToggle() {
  const { effective, setChoice } = useTheme();
  const next = effective === 'dark' ? 'light' : 'dark';
  return (
    <button
      type="button"
      className="icon-btn"
      onClick={() => setChoice(next)}
      aria-label={`Switch to the ${next} theme`}
      title={`Switch to the ${next} theme`}
    >
      {effective === 'dark' ? <Sun size={18} /> : <Moon size={18} />}
    </button>
  );
}

const CHOICES: { value: ThemeChoice; label: string; icon: typeof Sun }[] = [
  { value: 'system', label: 'System', icon: Monitor },
  { value: 'light', label: 'Light', icon: Sun },
  { value: 'dark', label: 'Dark', icon: Moon },
];

/** The three theme choices side by side, for the account menu. */
export function ThemeChoices() {
  const { choice, setChoice } = useTheme();
  return (
    <div className="segmented" role="group" aria-label="Theme">
      {CHOICES.map(({ value, label, icon: Icon }) => (
        <button key={value} type="button" aria-pressed={choice === value} onClick={() => setChoice(value)}>
          <Icon size={14} />
          {label}
        </button>
      ))}
    </div>
  );
}
