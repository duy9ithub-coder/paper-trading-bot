import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

// base './' de ban build tinh mo duoc tu moi duong dan (file/http server)
export default defineConfig({
  base: './',
  plugins: [react(), tailwindcss()],
})
