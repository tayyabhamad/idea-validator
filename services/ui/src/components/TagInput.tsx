import { Check, Plus, X } from 'lucide-react';
import { useId, useState } from 'react';
import type { KeyboardEvent } from 'react';

/** A labelled set of ready-made tags, shown as chips that add or remove one tag on click. */
export interface TagSuggestions {
  /** Shown above the chips. Leave empty for a single group without a caption. */
  label: string;
  items: string[];
}

interface TagInputProps {
  label: string;
  hint?: string;
  values: string[];
  onChange: (values: string[]) => void;
  /** The noun used in button names, for example "skill". */
  itemName: string;
  placeholder?: string;
  /** Chips to click instead of typing, in groups. */
  suggestions?: TagSuggestions[];
  /** The name of the list of added tags. Defaults to the label. */
  listLabel?: string;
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

/**
 * Add a suggested tag, or remove it when it is already in the list (in any letter case). The
 * suggestion is stored as written, commas included, so it is not split like typed text.
 */
export function toggleTag(values: string[], tag: string): string[] {
  const existing = values.find((value) => value.toLowerCase() === tag.toLowerCase());
  if (existing !== undefined) return values.filter((value) => value !== existing);
  return values.length >= MAX_TAGS ? values : [...values, tag];
}

function SuggestionGroups({
  groups,
  values,
  onChange,
  itemName,
}: {
  groups: TagSuggestions[];
  values: string[];
  onChange: (values: string[]) => void;
  itemName: string;
}) {
  const id = useId();
  const chosen = new Set(values.map((value) => value.toLowerCase()));
  const full = values.length >= MAX_TAGS;
  return (
    <div className="suggest-groups">
      {groups.map((group, index) => {
        const captionId = `${id}-${index}`;
        return (
          <div
            key={group.label || index}
            className="suggest-group"
            role="group"
            aria-labelledby={group.label ? captionId : undefined}
            aria-label={group.label ? undefined : `Suggested ${itemName}s`}
          >
            {group.label && (
              <p className="suggest-caption" id={captionId}>
                {group.label}
              </p>
            )}
            <div className="suggestions">
              {group.items.map((item) => {
                const pressed = chosen.has(item.toLowerCase());
                return (
                  <button
                    key={item}
                    type="button"
                    className="chip-btn chip-toggle"
                    aria-pressed={pressed}
                    disabled={!pressed && full}
                    onClick={() => onChange(toggleTag(values, item))}
                  >
                    {pressed ? <Check size={13} strokeWidth={2.6} aria-hidden="true" /> : <Plus size={13} aria-hidden="true" />}
                    {item}
                  </button>
                );
              })}
            </div>
          </div>
        );
      })}
      {full && <p className="hint">You have added the most there can be ({MAX_TAGS}). Remove one to add another.</p>}
    </div>
  );
}

/** A list of short tags: click a suggestion, or type one and press Enter, comma or Add. Each tag has a remove button. */
export function TagInput({ label, hint, values, onChange, itemName, placeholder, suggestions, listLabel }: TagInputProps) {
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
    <div className={`tag-picker${suggestions ? ' has-suggestions' : ''}`}>
      {suggestions && <SuggestionGroups groups={suggestions} values={values} onChange={onChange} itemName={itemName} />}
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
      </div>
      <div className="tag-list">
        {suggestions && (
          <p className="suggest-caption" aria-hidden="true">
            Your {itemName}s{values.length > 0 && <span className="count">{values.length}</span>}
          </p>
        )}
        {values.length === 0 ? (
          <p className="hint tags-empty">None added yet.</p>
        ) : (
          <ul className="tags" aria-label={`${listLabel ?? label}: ${values.length} added`}>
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
    </div>
  );
}
