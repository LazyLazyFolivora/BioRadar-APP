import { defineConfig } from 'vite';
import vue from '@vitejs/plugin-vue';
import { resolve } from 'node:path';

export default defineConfig(({ command }) => ({
  root: 'web',
  plugins: [vue()],
  resolve: { alias: command === 'serve' ? [
    { find: './framework.mjs', replacement: resolve('src/framework.js') }
  ] : [] },
  server: { host: '127.0.0.1', proxy: { '/api/v1/mobile': process.env.BIORADAR_GATEWAY || 'http://127.0.0.1:18765' } },
  define: command === 'build' ? { 'process.env.NODE_ENV': '"production"' } : {},
  build: {
    outDir: resolve('.vite/framework'), emptyOutDir: true, copyPublicDir: false,
    lib: { entry: resolve('src/framework.js'), formats: ['es'], fileName: () => 'framework.mjs' }
  }
}));
