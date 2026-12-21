import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, '../..', '');
  return {
    plugins: [react()],
    envDir: '../..',
    resolve: { alias: { '@': new URL('./src', import.meta.url).pathname } },
    server: {
      port: 5173,
      strictPort: true,
      proxy: {
        '/api': env.DASHBOARD_API_PROXY_TARGET || 'http://127.0.0.1:8000',
      },
    },
    test: {
      environment: 'jsdom',
      setupFiles: ['./src/setupTests.ts'],
    },
  };
});
