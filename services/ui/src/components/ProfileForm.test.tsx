import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { profile } from '../mocks/fixtures';
import { ProfileForm, totalHours, validateNumber } from './ProfileForm';

function total(): string {
  return screen.getByRole('status').textContent;
}

async function setNumber(label: RegExp, value: string) {
  const input = screen.getByLabelText(label);
  await userEvent.clear(input);
  if (value) await userEvent.type(input, value);
}

describe('ProfileForm', () => {
  it('shows the saved profile and the total hours it implies', () => {
    render(<ProfileForm initial={profile} onSave={vi.fn()} />);
    expect(screen.getByLabelText(/Hours per week/)).toHaveValue(10);
    expect(screen.getByLabelText('Weeks available')).toHaveValue(12);
    expect(screen.getByLabelText('Team size')).toHaveValue(2);
    expect(screen.getByLabelText('Compute')).toHaveValue('laptop');
    expect(screen.getByLabelText('Goal')).toHaveValue('portfolio');
    const skills = within(screen.getByRole('list', { name: 'Skills: 3 added' })).getAllByRole('listitem');
    expect(skills.map((item) => item.textContent)).toEqual(['python', 'react', 'sql']);
    // 10 hours x 12 weeks x 2 people
    expect(total()).toBe('240');
  });

  it('recomputes the total hours as the numbers change', async () => {
    render(<ProfileForm initial={profile} onSave={vi.fn()} />);
    await setNumber(/Hours per week/, '7.5');
    expect(total()).toBe('180');
    await setNumber(/Team size/, '3');
    expect(total()).toBe('270');
    await setNumber(/Weeks available/, '');
    expect(total()).toBe('—');
  });

  it('refuses out-of-range values, marks the field and does not save', async () => {
    const onSave = vi.fn();
    render(<ProfileForm initial={profile} onSave={onSave} />);
    await setNumber(/Hours per week/, '200');
    await setNumber(/Team size/, '0');
    await userEvent.click(screen.getByRole('button', { name: 'Save profile' }));

    const hours = screen.getByLabelText(/Hours per week/);
    expect(hours).toBeInvalid();
    expect(hours).toHaveAccessibleDescription('Hours per week must be between 0 and 168.');
    expect(hours).toHaveFocus();
    expect(screen.getByLabelText('Team size')).toHaveAccessibleDescription('Team size must be between 1 and 20.');
    expect(screen.getByLabelText('Weeks available')).toBeValid();
    expect(onSave).not.toHaveBeenCalled();
  });

  it('saves every field, including tags added and removed', async () => {
    const onSave = vi.fn().mockResolvedValue(undefined);
    render(<ProfileForm initial={profile} onSave={onSave} />);
    await userEvent.type(screen.getByLabelText('Skills'), 'docker{Enter}');
    await userEvent.click(screen.getByRole('button', { name: 'Remove skill sql' }));
    await userEvent.type(screen.getByLabelText('Interests'), 'healthcare, React');
    await userEvent.click(screen.getByRole('button', { name: 'Add interest' }));
    await setNumber(/Hours per week/, '8');
    await userEvent.selectOptions(screen.getByLabelText('Compute'), 'free_gpu');
    await userEvent.selectOptions(screen.getByLabelText('Goal'), 'startup');
    await userEvent.click(screen.getByRole('button', { name: 'Save profile' }));

    expect(onSave).toHaveBeenCalledExactlyOnceWith({
      user_id: 'u-demo',
      skills: ['python', 'react', 'docker'],
      hours_per_week: 8,
      weeks_available: 12,
      team_size: 2,
      compute: 'free_gpu',
      goal: 'startup',
      interests: ['developer tools', 'education', 'healthcare', 'React'],
      version: 3,
    });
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
  });
});
