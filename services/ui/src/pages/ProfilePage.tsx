import { useState } from 'react';

import { ApiError, getProfile, saveProfile } from '../api';
import type { StudentProfile } from '../api';
import { ProfileForm } from '../components/ProfileForm';
import { ErrorMessage, Loading } from '../components/States';
import { useLoad } from '../hooks/useLoad';
import { usePageTitle } from '../hooks/usePageTitle';
import { useSession } from '../hooks/useSession';

function emptyProfile(userId: string): StudentProfile {
  // The defaults of StudentProfile. Version 0 marks a profile that was never saved.
  return {
    user_id: userId,
    skills: [],
    hours_per_week: 10,
    weeks_available: 12,
    team_size: 1,
    compute: 'laptop',
    goal: 'course_project',
    interests: [],
    version: 0,
  };
}

export function ProfilePage() {
  usePageTitle('Profile');
  const session = useSession();
  const [saved, setSaved] = useState<StudentProfile | null>(null);
  const loaded = useLoad('profile', async (signal) => {
    try {
      return await getProfile(signal);
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) return null; // no profile yet
      throw error;
    }
  });

  const profile = saved ?? (loaded.status === 'ready' ? (loaded.data ?? emptyProfile(session?.user_id ?? '')) : null);

  return (
    <>
      <h1>Profile</h1>
      <p className="lead">
        Skills, time and goal decide the feasibility gate and the weights of the six dimensions. Every result is tied to
        the profile version it was computed with.
      </p>
      {loaded.status === 'loading' && <Loading label="Loading your profile" />}
      {loaded.status === 'error' && !saved && <ErrorMessage message={loaded.error} onRetry={loaded.reload} />}
      {profile && (
        <>
          <p className="version-line" role="status">
            {profile.version > 0 ? (
              <>
                Current profile version: <strong>{profile.version}</strong>
                {saved && '. Saved. Results from now on use this version.'}
              </>
            ) : (
              'No profile saved yet. Fill it in so results fit you.'
            )}
          </p>
          <ProfileForm
            key={profile.version}
            initial={profile}
            onSave={async (next) => {
              setSaved(await saveProfile(next));
            }}
          />
        </>
      )}
    </>
  );
}
