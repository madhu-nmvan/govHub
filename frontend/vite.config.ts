import { fileURLToPath, URL } from 'node:url'

import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  // `@/` is src/. Every intra-app import goes through it, so a file's
  // imports no longer encode how deep in the tree it happens to sit and
  // moving one does not rewrite its neighbours. The tsconfig `paths`
  // entry must stay in step with this or the editor and the build
  // disagree about what resolves.
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  server: {
    port: 5173,
    strictPort: true,
    headers: {
      // Vite injects the React Refresh preamble as an inline module in dev.
      // Blocking that preamble makes @vitejs/plugin-react reject every JSX
      // module before React can mount, leaving an otherwise healthy page
      // completely white. This header is local-dev-only; production CSP is
      // owned by the deployed web server.
      'Content-Security-Policy': "default-src 'self'; base-uri 'self'; connect-src 'self' ws:; font-src 'self' data:; frame-ancestors 'none'; img-src 'self' data:; object-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'",
      'Permissions-Policy': 'camera=(), geolocation=(), microphone=()',
      'Referrer-Policy': 'no-referrer',
      'X-Content-Type-Options': 'nosniff',
      'X-Frame-Options': 'DENY',
    },
    proxy: {
      '/task-admin-api': {
        target: 'http://127.0.0.1:4176',
        changeOrigin: false,
        rewrite: (path) => path.replace(/^\/task-admin-api/, '/api'),
      },
    },
  },
})
