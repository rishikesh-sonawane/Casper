import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    proxy: {
      '/ws': { target: 'http://127.0.0.1:8000', ws: true },
      '/health': { target: 'http://127.0.0.1:8000' },
      '/tts': { target: 'http://127.0.0.1:8000' },
      '/voices': { target: 'http://127.0.0.1:8000' },
      '/artifacts': { target: 'http://127.0.0.1:8000' },
      '/memory': { target: 'http://127.0.0.1:8000' },
      '/briefing': { target: 'http://127.0.0.1:8000' },
      '/settings': { target: 'http://127.0.0.1:8000' },
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    include: ['src/**/*.test.{ts,tsx}'],
  },
})
