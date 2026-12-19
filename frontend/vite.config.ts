import { fileURLToPath, URL } from 'node:url'

import { cpSync } from 'node:fs'
import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [vue(), {
    name: 'pdf-assets',
    buildStart() {
      for (const dir of ['cmaps', 'standard_fonts', 'wasm'])
        cpSync('node_modules/pdfjs-dist/' + dir, 'public/pdf/' + dir, {recursive:true})
    },
  }],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  server: {
    port: 5173,
    // 开发期把 /api 转发到 FastAPI，前端代码里始终写相对路径，免去 CORS 烦恼
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
})
