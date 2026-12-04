import { Plus, X } from 'lucide-react';
import { useId, useState } from 'react';
import type { KeyboardEvent } from 'react';

interface TagInputProps {
  label: string;
  hint?: string;
  values: string[];
  onChange: (values: string[]) => void;
  /** The noun used in button names, for example "skill". */
  itemName: string;
  placeholder?: string;
}

const MAX_TAGS = 30;
const MAX_LENGTH = 40;

export function addTags(values: string[], raw: string): string[] {
  const next = [...values];
  for (const part of raw.split(',')) {
    const tag = part.trim().replace(/\s+/g, ' ').slice(0, MAX_LENGTH);
    if (!tag || next.length >= MAX_TAGS) continue;
    if (!next.some((value) => value.toLowerCase() === tag.toLowerCase())) next.push(tag);
  }
  return next;
}

/** A list of short tags: type one and press Enter, comma or Add. Each tag has a remove button. */
export function TagInput({ label, hint, values, onChange, itemName, placeholder }: TagInputProps) {
  const id = useId();
  const [draft, setDraft] = useState('');

  function commit() {
    if (!draft.trim()) return;
    onChange(addTags(values, draft));
    setDraft('');
  }

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === 'Enter' || event.key === ',') {
      event.preventDefault();
      commit();
    }
  }

  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {hint && (
        <p className="hint" id={`${id}-hint`}>
          {hint}
        </p>
      )}
      <div className="tag-entry">
        <input
          id={id}
          type="text"
          value={draft}
          maxLength={200}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={onKeyDown}
          onBlur={commit}
          aria-describedby={hint ? `${id}-hint` : undefined}
          autoComplete="off"
          placeholder={placeholder}
        />
        <button type="button" onClick={commit}>
          <Plus size={16} />
          Add {itemName}
        </button>
      </div>
      {values.length === 0 ? (
        <p className="hint tags-empty">None added yet.</p>
      ) : (
        <ul className="tags" aria-label={`${label}: ${values.length} added`}>
          {values.map((value) => (
            <li key={value} className="tag">
              {value}
              <button
                type="button"
                className="tag-remove"
                aria-label={`Remove ${itemName} ${value}`}
                onClick={() => onChange(values.filter((item) => item !== value))}
              >
                <X size={13} strokeWidth={2.5} aria-hidden="true" />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
