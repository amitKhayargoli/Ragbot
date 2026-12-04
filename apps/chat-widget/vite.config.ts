import { defineConfig, loadEnv } from 'vite';
import preact from '@preact/preset-vite';

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, '../..', '');
  return {
    plugins: [preact()],
    base: '/widget/',
    envDir: '../..',
    server: {
      port: 5174,
      strictPort: true,
      proxy: {
        '/api': env.WIDGET_API_PROXY_TARGET
          || 'http://127.0.0.1:18000',
      },
    },
  };
});
