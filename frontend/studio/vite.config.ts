import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
const directory = path.dirname(fileURLToPath(import.meta.url))

export default defineConfig({
  root: path.resolve(directory),
  base: '/static/studio/',
  plugins: [react(), tailwindcss()],
  build: {
    outDir: path.resolve(directory, '../../app/static/studio'),
    emptyOutDir: true,
    sourcemap: false,
  },
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
        ws: true,
      },
      '/health': 'http://127.0.0.1:8000',
      '/design': 'http://127.0.0.1:8000',
    },
  },
})
