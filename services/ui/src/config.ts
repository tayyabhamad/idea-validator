// Runtime configuration. The container writes /config.js at start-up from the API_BASE_URL
// environment variable, so the same image runs against any gateway address.

declare global {
  interface Window {
    __CONFIG__?: { API_BASE_URL?: string };
  }
}

export class ConfigError extends Error {}

/** The gateway address without a trailing slash. Read on every call so tests can change it. */
export function apiBaseUrl(): string {
  const base = window.__CONFIG__?.API_BASE_URL;
  if (typeof base !== 'string' || base.trim() === '') {
    throw new ConfigError('The API address is not configured: /config.js did not set API_BASE_URL.');
  }
  return base.trim().replace(/\/+$/, '');
}
