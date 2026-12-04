import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

import { mockGateway } from './mock/plugin.ts';

// Development only. The browser calls the relative /api base from public/config.js and the
// dev server forwards it to the gateway named by API_PROXY_TARGET. When the variable is not
// set, a small in-memory mock of the gateway answers instead, so the UI runs on its own.
const proxyTarget = process.env.API_PROXY_TARGET;

export default defineConfig({
  plugins: [react(), ...(proxyTarget ? [] : [mockGateway()])],
  server: {
    port: 5173,
    proxy: proxyTarget
      ? { '/api': { target: proxyTarget, changeOrigin: true, rewrite: (path) => path.replace(/^\/api/, '') } }
      : undefined,
  },
  build: {
    target: 'es2022',
    sourcemap: false,
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    include: ['src/**/*.test.{ts,tsx}'],
    css: false,
    restoreMocks: true,
    testTimeout: 30_000,
  },
});
