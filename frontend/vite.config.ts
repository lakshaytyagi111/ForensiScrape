import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import path from 'path'

const backend = `http://${process.env.DEV_BACKEND_HOST || 'localhost'}:${process.env.DEV_BACKEND_PORT || 5000}`

// 1: reachable from this computer only
const local = process.env.DEV_LOCAL === '1'

// Same routing as nginx.conf: /api/x goes to /x on the backend
const proxy = {
  '^/api/': { target: backend, rewrite: (p: string) => p.replace(/^\/api/, '') },
  '/socket.io': { target: backend, ws: true },
}

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  preview: { proxy },
  server: {
    proxy,
    host: local ? 'localhost' : true,
    port: 5173,
    strictPort: true,
  },
})
