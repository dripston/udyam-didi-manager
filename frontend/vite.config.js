import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// The app lives at /app (FastAPI serves frontend/dist there). In dev, Vite proxies the API to :8000.
const api = { target: 'http://127.0.0.1:8000', changeOrigin: true }
export default defineConfig({
  base: '/app/',
  plugins: [react()],
  server: { port: 5173, proxy: { '/api': api, '/sim': api } },
})
