import { defineConfig, loadEnv } from 'vite';
import preact from '@preact/preset-vite';

export default defineConfig(({ command, mode }) => {
  const env = loadEnv(mode, '../..', '');
  return {
    plugins: [preact()],
    base: command === 'build' ? './' : '/widget/',
    envDir: '../..',
    build: {
      rollupOptions: {
        input: {
          main: new URL('./index.html', import.meta.url).pathname,
          embed: new URL('./src/embed.tsx', import.meta.url).pathname,
        },
        output: {
          entryFileNames: (chunk) => chunk.name === 'embed' ? 'embed.js' : 'assets/[name]-[hash].js',
        },
      },
    },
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
