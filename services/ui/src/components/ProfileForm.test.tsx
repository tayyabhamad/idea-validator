import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { profile } from '../mocks/fixtures';
import { hoursSentence, ProfileForm, totalHours, validateNumber } from './ProfileForm';
import { toggleTag } from './TagInput';

const HOURS = 'Hours per week, each person';
const WEEKS = 'Weeks until your deadline';
const TEAM = 'Team size';

function total(): string {
  return screen.getByRole('status').textContent;
}

async function setNumber(label: string, value: string) {
  const input = screen.getByLabelText(label);
  await userEvent.clear(input);
  if (value) await userEvent.type(input, value);
}

function skillList(): string[] {
  return within(screen.getByRole('list', { name: /^Skills: / }))
    .getAllByRole('listitem')
    .map((item) => item.textContent);
}

describe('ProfileForm', () => {
  it('shows the saved profile and the total hours it implies', () => {
    render(<ProfileForm initial={profile} onSave={vi.fn()} />);
    expect(screen.getByLabelText(HOURS)).toHaveValue(10);
    expect(screen.getByLabelText(WEEKS)).toHaveValue(12);
    expect(screen.getByLabelText(TEAM)).toHaveValue(2);
    expect(screen.getByRole('radio', { name: 'Laptop only' })).toBeChecked();
    expect(screen.getByRole('radio', { name: 'Portfolio' })).toBeChecked();
    expect(screen.getByRole('radio', { name: 'Portfolio' })).toHaveAccessibleDescription('Something you can show to employers or clients');
    expect(skillList()).toEqual(['python', 'react', 'sql']);
    expect(total()).toBe('2 people × 10 h a week × 12 weeks = 240 hours in total');
    expect(screen.getByText(/compares this total with the build effort/)).toBeInTheDocument();
  });

  it('recomputes the total hours as the numbers change', async () => {
    render(<ProfileForm initial={profile} onSave={vi.fn()} />);
    await setNumber(HOURS, '7.5');
    expect(total()).toBe('2 people × 7.5 h a week × 12 weeks = 180 hours in total');
    await setNumber(TEAM, '3');
    expect(total()).toBe('3 people × 7.5 h a week × 12 weeks = 270 hours in total');
    await setNumber(WEEKS, '');
    expect(total()).toBe('Fill in all three numbers to see your total hours.');
  });

  it('steps the team size with − and +, within 1 to 20, and sets common values with one click', async () => {
    render(<ProfileForm initial={{ ...profile, team_size: 1 }} onSave={vi.fn()} />);
    const fewer = screen.getByRole('button', { name: 'Decrease team size' });
    const more = screen.getByRole('button', { name: 'Increase team size' });
    expect(fewer).toBeDisabled();
    await userEvent.click(more);
    await userEvent.click(more);
    expect(screen.getByLabelText(TEAM)).toHaveValue(3);
    await userEvent.click(fewer);
    expect(screen.getByLabelText(TEAM)).toHaveValue(2);
    await setNumber(TEAM, '20');
    expect(more).toBeDisabled();

    const presets = screen.getByRole('group', { name: 'Common values for hours per week' });
    await userEvent.click(within(presets).getByRole('button', { name: '30' }));
    expect(screen.getByLabelText(HOURS)).toHaveValue(30);
    expect(within(presets).getByRole('button', { name: '30' })).toHaveAttribute('aria-pressed', 'true');
    await setNumber(HOURS, '7.5');
    await userEvent.click(screen.getByRole('button', { name: 'Increase hours per week' }));
    expect(screen.getByLabelText(HOURS)).toHaveValue(8);
  });

  it('adds a skill by clicking its chip and removes it on a second click', async () => {
    render(<ProfileForm initial={profile} onSave={vi.fn()} />);
    const web = screen.getByRole('group', { name: 'Web' });
    const typescript = within(web).getByRole('button', { name: 'TypeScript' });
    expect(typescript).toHaveAttribute('aria-pressed', 'false');
    await userEvent.click(typescript);
    expect(typescript).toHaveAttribute('aria-pressed', 'true');
    expect(skillList()).toEqual(['python', 'react', 'sql', 'TypeScript']);

    await userEvent.click(typescript);
    expect(typescript).toHaveAttribute('aria-pressed', 'false');
    expect(skillList()).toEqual(['python', 'react', 'sql']);

    // A skill already in the list in other letters shows as chosen, and the chip removes it.
    const react = within(web).getByRole('button', { name: 'React' });
    expect(react).toHaveAttribute('aria-pressed', 'true');
    await userEvent.click(react);
    expect(skillList()).toEqual(['python', 'sql']);
  });

  it('keeps an interest chip with a comma in it as one interest', async () => {
    render(<ProfileForm initial={{ ...profile, interests: [] }} onSave={vi.fn()} />);
    const fields = screen.getByRole('group', { name: 'Suggested interests' });
    await userEvent.click(within(fields).getByRole('button', { name: 'Travel, food and maps' }));
    const list = within(screen.getByRole('list', { name: 'Interests: 1 added' })).getAllByRole('listitem');
    expect(list.map((item) => item.textContent)).toEqual(['Travel, food and maps']);
  });

  it('refuses out-of-range values, marks the field and does not save', async () => {
    const onSave = vi.fn();
    render(<ProfileForm initial={profile} onSave={onSave} />);
    await setNumber(HOURS, '200');
    await setNumber(TEAM, '0');
    await userEvent.click(screen.getByRole('button', { name: 'Save profile' }));

    const hours = screen.getByLabelText(HOURS);
    expect(hours).toBeInvalid();
    expect(hours).toHaveAccessibleDescription('A typical week, not the best one. Hours per week must be between 0 and 168.');
    // The first wrong field in the order shown gets the focus.
    expect(screen.getByLabelText(TEAM)).toHaveFocus();
    expect(screen.getByLabelText(TEAM)).toHaveAccessibleDescription(/Team size must be between 1 and 20\.$/);
    expect(screen.getByLabelText(WEEKS)).toBeValid();
    expect(onSave).not.toHaveBeenCalled();
  });

  it('saves every field, including tags typed, clicked and removed', async () => {
    const onSave = vi.fn().mockResolvedValue(undefined);
    render(<ProfileForm initial={profile} onSave={onSave} />);
    expect(screen.getByText('Saving creates a new profile version.')).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText('Other skills'), 'docker{Enter}');
    await userEvent.click(screen.getByRole('button', { name: 'Remove skill sql' }));
    await userEvent.click(screen.getByRole('button', { name: 'n8n' }));
    await userEvent.type(screen.getByLabelText('Other fields'), 'healthcare, React');
    await userEvent.click(screen.getByRole('button', { name: 'Add interest' }));
    await userEvent.click(screen.getByRole('button', { name: 'Personal finance' }));
    await setNumber(HOURS, '8');
    await userEvent.click(screen.getByRole('radio', { name: 'Free GPU' }));
    await userEvent.click(screen.getByRole('radio', { name: 'Startup' }));
    expect(screen.getByText('You have unsaved changes.')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Save profile' }));

    expect(onSave).toHaveBeenCalledExactlyOnceWith({
      user_id: 'u-demo',
      skills: ['python', 'react', 'docker', 'n8n'],
      hours_per_week: 8,
      weeks_available: 12,
      team_size: 2,
      compute: 'free_gpu',
      goal: 'startup',
      interests: ['developer tools', 'education', 'healthcare', 'React', 'Personal finance'],
      version: 3,
    });
  });

  it('moves between the goal cards with the arrow keys', async () => {
    render(<ProfileForm initial={profile} onSave={vi.fn()} />);
    screen.getByRole('radio', { name: 'Portfolio' }).focus();
    await userEvent.keyboard('{ArrowRight}');
    expect(screen.getByRole('radio', { name: 'Startup' })).toBeChecked();
    expect(screen.getByRole('group', { name: 'Goal' })).toBeInTheDocument();
  });

  it('shows the error when saving fails', async () => {
    render(<ProfileForm initial={profile} onSave={vi.fn().mockRejectedValue(new Error('The server could not be reached.'))} />);
    await userEvent.click(screen.getByRole('button', { name: 'Save profile' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('The server could not be reached.');
    expect(screen.getByRole('button', { name: 'Save profile' })).toBeEnabled();
  });

  it('validates numbers against the limits of the StudentProfile schema', () => {
    expect(validateNumber('hours_per_week', '168')).toBeNull();
    expect(validateNumber('hours_per_week', '168.5')).toMatch(/between 0 and 168/);
    expect(validateNumber('weeks_available', '-1')).toMatch(/between 0 and 104/);
    expect(validateNumber('team_size', '2.5')).toMatch(/whole number/);
    expect(validateNumber('team_size', '')).toMatch(/required/);
    expect(totalHours(10, 12, 2)).toBe(240);
    expect(hoursSentence(30, 4, 3)).toBe('3 people × 30 h a week × 4 weeks = 360 hours in total');
    expect(hoursSentence(10, 1, 1)).toBe('1 person × 10 h a week × 1 week = 10 hours in total');
  });

  it('toggles suggested tags without letter case mattering', () => {
    expect(toggleTag(['python'], 'Python')).toEqual([]);
    expect(toggleTag(['python'], 'Docker')).toEqual(['python', 'Docker']);
  });
});
