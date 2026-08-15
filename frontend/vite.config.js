import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { VitePWA } from 'vite-plugin-pwa'

export default defineConfig({
  plugins: [
    vue(),
    VitePWA({
      registerType: 'autoUpdate',
      includeAssets: ['favicon.svg'],
      manifest: {
        name: '清流简报',
        short_name: '清流',
        description: '可自部署的 AI 资讯简报系统',
        lang: 'zh-CN',
        display: 'standalone',
        start_url: '/',
        background_color: '#f8fafc',
        theme_color: '#0f766e',
        icons: [
          { src: '/favicon.svg', sizes: 'any', type: 'image/svg+xml', purpose: 'any' }
        ]
      },
      workbox: {
        cleanupOutdatedCaches: true,
        globPatterns: ['**/*.{js,css,svg,webmanifest}']
      }
    })
  ],
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://127.0.0.1:8765'
    }
  },
  test: {
    environment: 'jsdom',
    globals: true
  }
})
