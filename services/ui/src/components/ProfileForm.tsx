import { CircleAlert, Clock, Save, Target, Wrench } from 'lucide-react';
import { useId, useState } from 'react';
import type { ReactNode } from 'react';
import type { FormEvent } from 'react';

import { errorMessage } from '../api';
import type { Compute, Goal, StudentProfile } from '../api';
import { formatNumber } from '../lib/labels';
import { TagInput } from './TagInput';

interface ProfileFormProps {
  initial: StudentProfile;
  /** Save the profile. The form shows the error if this rejects. */
  onSave: (profile: StudentProfile) => Promise<void>;
}

type NumberField = 'hours_per_week' | 'weeks_available' | 'team_size';

// Limits copied from StudentProfile in ivcommon/schemas.py.
const LIMITS: Record<NumberField, { label: string; min: number; max: number; integer: boolean; step: string }> = {
  hours_per_week: { label: 'Hours per week (per person)', min: 0, max: 168, integer: false, step: '0.5' },
  weeks_available: { label: 'Weeks available', min: 0, max: 104, integer: false, step: '0.5' },
  team_size: { label: 'Team size', min: 1, max: 20, integer: true, step: '1' },
};
const NUMBER_FIELDS = Object.keys(LIMITS) as NumberField[];

const COMPUTE_OPTIONS: { value: Compute; label: string }[] = [
  { value: 'laptop', label: 'Laptop only' },
  { value: 'free_gpu', label: 'Free GPU (for example a hosted notebook)' },
  { value: 'paid', label: 'Paid compute' },
];
const GOAL_OPTIONS: { value: Goal; label: string }[] = [
  { value: 'startup', label: 'Startup' },
  { value: 'portfolio', label: 'Portfolio' },
  { value: 'course_project', label: 'Course project' },
];

export function validateNumber(field: NumberField, raw: string): string | null {
  const { label, min, max, integer } = LIMITS[field];
  const name = label.replace(/ \(.*\)$/, '');
  if (raw.trim() === '') return `${name} is required.`;
  const value = Number(raw);
  if (!Number.isFinite(value)) return `${name} must be a number.`;
  if (integer && !Number.isInteger(value)) return `${name} must be a whole number.`;
  if (value < min || value > max) return `${name} must be between ${min} and ${max}.`;
  return null;
}

/** Hours the whole team can spend: per-person weekly hours x weeks x people. */
export function totalHours(hoursPerWeek: number, weeks: number, teamSize: number): number {
  return hoursPerWeek * weeks * teamSize;
}

function Section({ icon, title, hint, children }: { icon: ReactNode; title: string; hint: string; children: ReactNode }) {
  return (
    <section className="form-section">
      <div className="form-section-head">
        <span className="icon-tile small" aria-hidden="true">
          {icon}
        </span>
        <div>
          <h2>{title}</h2>
          <p className="hint">{hint}</p>
        </div>
      </div>
      <div className="form-section-body">{children}</div>
    </section>
  );
}

export function ProfileForm({ initial, onSave }: ProfileFormProps) {
  const id = useId();
  const [numbers, setNumbers] = useState<Record<NumberField, string>>({
    hours_per_week: String(initial.hours_per_week),
    weeks_available: String(initial.weeks_available),
    team_size: String(initial.team_size),
  });
  const [skills, setSkills] = useState(initial.skills);
  const [interests, setInterests] = useState(initial.interests);
  const [compute, setCompute] = useState<Compute>(initial.compute);
  const [goal, setGoal] = useState<Goal>(initial.goal);
  const [submitted, setSubmitted] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);

  const errors = Object.fromEntries(NUMBER_FIELDS.map((field) => [field, validateNumber(field, numbers[field])])) as Record<
    NumberField,
    string | null
  >;
  const valid = NUMBER_FIELDS.every((field) => errors[field] === null);
  const total = valid ? totalHours(Number(numbers.hours_per_week), Number(numbers.weeks_available), Number(numbers.team_size)) : null;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSubmitted(true);
    setSaveError(null);
    const firstInvalid = NUMBER_FIELDS.find((field) => errors[field] !== null);
    if (firstInvalid) {
      document.getElementById(`${id}-${firstInvalid}`)?.focus();
      return;
    }
    setSaving(true);
    try {
      await onSave({
        ...initial,
        skills,
        interests,
        compute,
        goal,
        hours_per_week: Number(numbers.hours_per_week),
        weeks_available: Number(numbers.weeks_available),
        team_size: Number(numbers.team_size),
      });
    } catch (error) {
      setSaveError(errorMessage(error));
    } finally {
      setSaving(false);
    }
  }

  return (
    <form className="panel form profile-form" onSubmit={(event) => void submit(event)} noValidate aria-label="Profile">
      <Section
        icon={<Wrench size={16} />}
        title="Skills and interests"
        hint="Ideas are matched to what you can build and the topics you care about."
      >
        <TagInput
          label="Skills"
          hint="What the team can already do, for example python, react, sql."
          itemName="skill"
          placeholder="Type and press Enter"
          values={skills}
          onChange={setSkills}
        />
        <TagInput
          label="Interests"
          hint="Topics or niches to look in, for example developer tools, education."
          itemName="interest"
          placeholder="Type and press Enter"
          values={interests}
          onChange={setInterests}
        />
      </Section>

      <Section
        icon={<Clock size={16} />}
        title="Time and team"
        hint="The feasibility gate compares the hours you have with the build effort."
      >
        <div className="field-row">
          {NUMBER_FIELDS.map((field) => {
            const limits = LIMITS[field];
            const error = submitted ? errors[field] : null;
            return (
              <div className="field" key={field}>
                <label htmlFor={`${id}-${field}`}>{limits.label}</label>
                <input
                  id={`${id}-${field}`}
                  type="number"
                  inputMode={limits.integer ? 'numeric' : 'decimal'}
                  min={limits.min}
                  max={limits.max}
                  step={limits.step}
                  value={numbers[field]}
                  onChange={(event) => setNumbers({ ...numbers, [field]: event.target.value })}
                  aria-invalid={error ? true : undefined}
                  aria-describedby={error ? `${id}-${field}-error` : undefined}
                  required
                />
                {error && (
                  <p className="field-error" id={`${id}-${field}-error`}>
                    {error}
                  </p>
                )}
              </div>
            );
          })}
        </div>
        <div className="total-hours">
          <span className="eyebrow">Total hours</span>
          <output htmlFor={NUMBER_FIELDS.map((field) => `${id}-${field}`).join(' ')}>{total === null ? '—' : formatNumber(total)}</output>
          <span className="hint">Hours per week × weeks × team size.</span>
        </div>
      </Section>

      <Section icon={<Target size={16} />} title="Goal and compute" hint="The goal sets the weights of the six dimensions.">
        <div className="field-row">
          <div className="field">
            <label htmlFor={`${id}-goal`}>Goal</label>
            <select id={`${id}-goal`} value={goal} onChange={(event) => setGoal(event.target.value as Goal)}>
              {GOAL_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
            <p className="hint">The goal picks the weights of the six dimensions.</p>
          </div>
          <div className="field">
            <label htmlFor={`${id}-compute`}>Compute</label>
            <select id={`${id}-compute`} value={compute} onChange={(event) => setCompute(event.target.value as Compute)}>
              {COMPUTE_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
            <p className="hint">The feasibility score checks whether an idea needs more compute than this.</p>
          </div>
        </div>
      </Section>

      {saveError && (
        <p className="field-error" role="alert">
          <CircleAlert size={16} />
          {saveError}
        </p>
      )}
      <div className="actions form-actions">
        <button type="submit" className="primary" disabled={saving}>
          <Save size={16} />
          {saving ? 'Saving…' : 'Save profile'}
        </button>
      </div>
    </form>
  );
}
