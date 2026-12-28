import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// npm run build writes ../web_dist, which web_server.py serves and updates deliver.
// npm run dev: the screen asks the running Python server for data.
export default defineConfig({
  plugins: [react()],
  build: { outDir: '../web_dist', emptyOutDir: true },
  server: { port: 5173, proxy: { '/api': 'http://127.0.0.1:8620' } },
})
