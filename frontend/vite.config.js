import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { VitePWA } from 'vite-plugin-pwa'

export default defineConfig({
  plugins: [
    vue(),
    VitePWA({
      registerType: 'autoUpdate',
      includeAssets: ['favicon.svg', 'apple-touch-icon.png', 'pwa-192.png', 'pwa-512.png'],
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
          { src: '/favicon.svg', sizes: 'any', type: 'image/svg+xml', purpose: 'any' },
          { src: '/pwa-192.png', sizes: '192x192', type: 'image/png', purpose: 'any' },
          { src: '/pwa-512.png', sizes: '512x512', type: 'image/png', purpose: 'any' },
          { src: '/pwa-512.png', sizes: '512x512', type: 'image/png', purpose: 'maskable' }
        ]
      },
      workbox: {
        cleanupOutdatedCaches: true,
        globPatterns: ['**/*.{js,css,svg,webmanifest}'],
        runtimeCaching: [
          {
            // 简报/文章/收藏等 GET 数据：网络优先，离线回退到缓存
            urlPattern: ({ url }) => url.pathname.startsWith('/api/') && url.pathname !== '/api/pipeline/run',
            handler: 'NetworkFirst',
            options: {
              cacheName: 'qingliu-api',
              networkTimeoutSeconds: 5,
              expiration: {
                maxEntries: 100,
                maxAgeSeconds: 30 * 24 * 60 * 60 // 30 天
              },
              cacheableResponse: {
                statuses: [0, 200]
              }
            }
          },
          {
            // 文章正文：网络优先 + 缓存，离线可读已看过的正文
            urlPattern: ({ url }) => url.pathname.includes('/content'),
            handler: 'NetworkFirst',
            options: {
              cacheName: 'qingliu-content',
              networkTimeoutSeconds: 8,
              expiration: {
                maxEntries: 50,
                maxAgeSeconds: 30 * 24 * 60 * 60
              },
              cacheableResponse: {
                statuses: [0, 200]
              }
            }
          }
        ]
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
