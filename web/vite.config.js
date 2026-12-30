import { resolve } from 'node:path';
import { defineConfig } from 'vite';

export default defineConfig({
  build: {
    rollupOptions: {
      input: {
        home: resolve(import.meta.dirname, 'index.html'),
        verify: resolve(import.meta.dirname, 'verify/index.html'),
        wallet: resolve(import.meta.dirname, 'wallet/index.html'),
        security: resolve(import.meta.dirname, 'security/index.html'),
        docs: resolve(import.meta.dirname, 'docs/index.html'),
        history: resolve(import.meta.dirname, 'history/index.html'),
      },
    },
  },
});
