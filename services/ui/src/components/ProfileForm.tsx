import { CircleAlert, Compass, Minus, Plus, Save, Target, Users, Wrench } from 'lucide-react';
import { useId, useState } from 'react';
import type { ReactNode } from 'react';
import type { FormEvent } from 'react';

import { errorMessage } from '../api';
import type { Compute, Goal, StudentProfile } from '../api';
import { formatNumber } from '../lib/labels';
import { TagInput } from './TagInput';
import type { TagSuggestions } from './TagInput';

interface ProfileFormProps {
  initial: StudentProfile;
  /** Save the profile. The form shows the error if this rejects. */
  onSave: (profile: StudentProfile) => Promise<void>;
}

type NumberField = 'hours_per_week' | 'weeks_available' | 'team_size';

interface Limits {
  label: string;
  /** The name used in error messages. */
  name: string;
  hint: string;
  unit: string;
  min: number;
  max: number;
  integer: boolean;
  /** How much the − and + buttons change the value. */
  step: number;
  /** Common values, one click each. */
  presets: number[];
}

// Limits copied from StudentProfile in ivcommon/schemas.py.
const LIMITS: Record<NumberField, Limits> = {
  team_size: {
    label: 'Team size',
    name: 'Team size',
    hint: 'Everyone building it, you too.',
    unit: 'people',
    min: 1,
    max: 20,
    integer: true,
    step: 1,
    presets: [],
  },
  hours_per_week: {
    label: 'Hours per week, each person',
    name: 'Hours per week',
    hint: 'A typical week, not the best one.',
    unit: 'h a week',
    min: 0,
    max: 168,
    integer: false,
    step: 1,
    presets: [5, 10, 20, 30, 40],
  },
  weeks_available: {
    label: 'Weeks until your deadline',
    name: 'Weeks',
    hint: 'Until the demo or hand-in.',
    unit: 'weeks',
    min: 0,
    max: 104,
    integer: false,
    step: 1,
    presets: [4, 8, 12, 16, 24],
  },
};
const NUMBER_FIELDS = Object.keys(LIMITS) as NumberField[];

const SKILL_GROUPS: TagSuggestions[] = [
  {
    label: 'AI and automation',
    items: ['Python', 'n8n', 'LangChain', 'OpenAI API', 'RAG', 'AI agents', 'Chatbots', 'Zapier', 'Make.com', 'Whisper'],
  },
  {
    label: 'Web',
    items: ['JavaScript', 'TypeScript', 'React', 'Node.js', 'Next.js', 'FastAPI', 'Supabase', 'PostgreSQL', 'Stripe', 'REST APIs'],
  },
  { label: 'Mobile', items: ['Flutter', 'React Native', 'Kotlin', 'Swift'] },
  { label: 'Data and ML', items: ['SQL', 'pandas', 'Machine learning', 'Data visualisation', 'Scraping'] },
  { label: 'Cloud and DevOps', items: ['Docker', 'Kubernetes', 'CI/CD', 'AWS'] },
  { label: 'Other', items: ['UI/UX design', 'Figma', 'Unity', 'C++', 'Embedded and IoT'] },
];

const INTEREST_GROUPS: TagSuggestions[] = [
  {
    label: '',
    items: [
      'Small businesses',
      'Students and teachers',
      'Health and fitness',
      'Personal finance',
      'Creators and media',
      'Music and audio',
      'Games and puzzles',
      'Travel, food and maps',
      'Privacy and security',
      'Hardware and IoT',
      'Climate and energy',
      'Developer tools',
      'Customer support',
      'Productivity',
      'Documents and PDFs',
    ],
  },
];

const GOAL_OPTIONS: { value: Goal; label: string; description: string }[] = [
  { value: 'course_project', label: 'Course project', description: 'Finishable in the time you have and teaches you something' },
  { value: 'portfolio', label: 'Portfolio', description: 'Something you can show to employers or clients' },
  { value: 'startup', label: 'Startup', description: 'Someone would pay for it' },
];
const COMPUTE_OPTIONS: { value: Compute; label: string; description: string }[] = [
  { value: 'laptop', label: 'Laptop only', description: 'No GPU: it has to run on an ordinary computer' },
  { value: 'free_gpu', label: 'Free GPU', description: 'For example a hosted notebook' },
  { value: 'paid', label: 'Paid compute', description: 'You can pay for cloud GPUs or servers' },
];

export function validateNumber(field: NumberField, raw: string): string | null {
  const { name, min, max, integer } = LIMITS[field];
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

/** "3 people × 30 h a week × 4 weeks = 360 hours in total" */
export function hoursSentence(hoursPerWeek: number, weeks: number, teamSize: number): string {
  const people = `${formatNumber(teamSize)} ${teamSize === 1 ? 'person' : 'people'}`;
  const span = `${formatNumber(weeks)} ${weeks === 1 ? 'week' : 'weeks'}`;
  const total = totalHours(hoursPerWeek, weeks, teamSize);
  return `${people} × ${formatNumber(hoursPerWeek)} h a week × ${span} = ${formatNumber(total)} ${total === 1 ? 'hour' : 'hours'} in total`;
}

/** The value one step up or down, kept inside the limits. A value that is not a number starts from the bottom. */
function stepped(field: NumberField, raw: string, direction: 1 | -1): string {
  const { min, max, step } = LIMITS[field];
  const value = Number(raw);
  if (raw.trim() === '' || !Number.isFinite(value)) return String(min);
  // From 7.5, + goes to 8 and − to 7, so the buttons land on whole steps.
  const next = direction === 1 ? Math.floor(value / step) * step + step : Math.ceil(value / step) * step - step;
  return String(Math.min(max, Math.max(min, next)));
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

function ChoiceGroup<T extends string>({
  legend,
  name,
  options,
  value,
  onChange,
}: {
  legend: string;
  name: string;
  options: { value: T; label: string; description: string }[];
  value: T;
  onChange: (value: T) => void;
}) {
  const id = useId();
  return (
    <fieldset className="choice-group">
      <legend>{legend}</legend>
      <div className="choices">
        {options.map((option) => (
          <label key={option.value} className="choice">
            <input
              type="radio"
              name={name}
              value={option.value}
              checked={value === option.value}
              onChange={() => onChange(option.value)}
              aria-labelledby={`${id}-${option.value}`}
              aria-describedby={`${id}-${option.value}-desc`}
            />
            <span className="choice-text">
              <span className="choice-title" id={`${id}-${option.value}`}>
                {option.label}
              </span>
              <span className="choice-desc" id={`${id}-${option.value}-desc`}>
                {option.description}
              </span>
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

export function ProfileForm({ initial, onSave }: ProfileFormProps) {
  const id = useId();
  const initialNumbers: Record<NumberField, string> = {
    hours_per_week: String(initial.hours_per_week),
    weeks_available: String(initial.weeks_available),
    team_size: String(initial.team_size),
  };
  const [numbers, setNumbers] = useState(initialNumbers);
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
  const changed =
    NUMBER_FIELDS.some((field) => numbers[field] !== initialNumbers[field]) ||
    skills.join('\n') !== initial.skills.join('\n') ||
    interests.join('\n') !== initial.interests.join('\n') ||
    compute !== initial.compute ||
    goal !== initial.goal;

  function setNumber(field: NumberField, value: string) {
    setNumbers((current) => ({ ...current, [field]: value }));
  }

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
        icon={<Users size={16} />}
        title="Your team and time"
        hint="How many of you there are and how much time you can give. Click − and + or a common value."
      >
        <div className="number-fields">
          {NUMBER_FIELDS.map((field) => {
            const limits = LIMITS[field];
            const error = submitted ? errors[field] : null;
            const value = Number(numbers[field]);
            const known = numbers[field].trim() !== '' && Number.isFinite(value);
            const describedBy = [`${id}-${field}-hint`, error ? `${id}-${field}-error` : ''].filter(Boolean).join(' ');
            return (
              <div className="field number-field" key={field}>
                <label htmlFor={`${id}-${field}`}>{limits.label}</label>
                <p className="hint" id={`${id}-${field}-hint`}>
                  {limits.hint}
                </p>
                <div className="number-controls">
                  <div className="stepper">
                    <button
                      type="button"
                      className="stepper-btn"
                      onClick={() => setNumber(field, stepped(field, numbers[field], -1))}
                      disabled={known && value <= limits.min}
                      aria-label={`Decrease ${limits.name.toLowerCase()}`}
                    >
                      <Minus size={16} aria-hidden="true" />
                    </button>
                    <input
                      id={`${id}-${field}`}
                      type="number"
                      inputMode={limits.integer ? 'numeric' : 'decimal'}
                      min={limits.min}
                      max={limits.max}
                      step={limits.integer ? 1 : 0.5}
                      value={numbers[field]}
                      onChange={(event) => setNumber(field, event.target.value)}
                      aria-invalid={error ? true : undefined}
                      aria-describedby={describedBy}
                      required
                    />
                    <button
                      type="button"
                      className="stepper-btn"
                      onClick={() => setNumber(field, stepped(field, numbers[field], 1))}
                      disabled={known && value >= limits.max}
                      aria-label={`Increase ${limits.name.toLowerCase()}`}
                    >
                      <Plus size={16} aria-hidden="true" />
                    </button>
                  </div>
                  <span className="number-unit" aria-hidden="true">
                    {limits.unit}
                  </span>
                  {limits.presets.length > 0 && (
                    <div className="presets" role="group" aria-label={`Common values for ${limits.name.toLowerCase()}`}>
                      {limits.presets.map((preset) => (
                        <button
                          key={preset}
                          type="button"
                          className="chip-btn preset"
                          aria-pressed={known && value === preset}
                          onClick={() => setNumber(field, String(preset))}
                        >
                          {preset}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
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
          <output htmlFor={NUMBER_FIELDS.map((field) => `${id}-${field}`).join(' ')}>
            {valid
              ? hoursSentence(Number(numbers.hours_per_week), Number(numbers.weeks_available), Number(numbers.team_size))
              : 'Fill in all three numbers to see your total hours.'}
          </output>
          <p className="hint">The feasibility gate compares this total with the build effort of each idea.</p>
        </div>
      </Section>

      <Section icon={<Wrench size={16} />} title="Skills" hint="Click what the team can already do. Ideas are matched to it.">
        <TagInput
          label="Other skills"
          listLabel="Skills"
          hint="Something that is not in the list? Type it and press Enter."
          itemName="skill"
          placeholder="For example Rust or Godot"
          values={skills}
          onChange={setSkills}
          suggestions={SKILL_GROUPS}
        />
      </Section>

      <Section
        icon={<Compass size={16} />}
        title="Interests"
        hint="Fields you would like to build for. Pick several different fields to get more varied ideas."
      >
        <TagInput
          label="Other fields"
          listLabel="Interests"
          hint="Type a field of your own and press Enter."
          itemName="interest"
          placeholder="For example agriculture"
          values={interests}
          onChange={setInterests}
          suggestions={INTEREST_GROUPS}
        />
      </Section>

      <Section
        icon={<Target size={16} />}
        title="Goal and compute"
        hint="The goal sets the weights of the six dimensions. Compute decides which ideas are feasible."
      >
        <ChoiceGroup legend="Goal" name={`${id}-goal`} options={GOAL_OPTIONS} value={goal} onChange={setGoal} />
        <ChoiceGroup legend="Compute" name={`${id}-compute`} options={COMPUTE_OPTIONS} value={compute} onChange={setCompute} />
      </Section>

      <div className="save-bar">
        {saveError ? (
          <p className="field-error" role="alert">
            <CircleAlert size={16} />
            {saveError}
          </p>
        ) : (
          <p className={`save-state${changed ? ' is-changed' : ''}`}>
            {changed ? 'You have unsaved changes.' : 'Saving creates a new profile version.'}
          </p>
        )}
        <button type="submit" className="primary" disabled={saving}>
          <Save size={16} />
          {saving ? 'Saving…' : 'Save profile'}
        </button>
      </div>
    </form>
  );
}
