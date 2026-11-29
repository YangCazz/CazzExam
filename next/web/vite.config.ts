import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
export default defineConfig({
  plugins: [vue()],
  server: {
    port: 5174,
    strictPort: true,
    proxy: {
      '/api': {
        target: process.env.CAZZEXAM_NEXT_API ?? 'http://127.0.0.1:8010',
        changeOrigin: false,
      },
    },
  },
})
