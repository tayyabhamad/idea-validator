import '@testing-library/jest-dom/vitest';

import { cleanup, configure } from '@testing-library/react';
import { afterEach, beforeEach, vi } from 'vitest';

import { setSession } from '../api/client';

// The default of one second is too short on a busy machine or a slow CI runner.
configure({ asyncUtilTimeout: 8000 });

beforeEach(() => {
  window.__CONFIG__ = { API_BASE_URL: '/api' };
});

afterEach(() => {
  cleanup();
  setSession(null);
  vi.unstubAllGlobals();
});
