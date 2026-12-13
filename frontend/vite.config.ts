import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { VitePWA } from 'vite-plugin-pwa'

export default defineConfig({
  plugins: [
    react(),
    tailwindcss(),
    VitePWA({
      registerType: 'autoUpdate',
      includeAssets: ['favicon.svg', 'voice-samples/*.mp3'],
      manifest: {
        name: 'ASI — Adaptive Symbolic Interface',
        short_name: 'ASI',
        description: 'Personalized pain management support system',
        theme_color: '#1d4ed8',
        background_color: '#ffffff',
        display: 'standalone',
        orientation: 'portrait',
        scope: '/',
        start_url: '/',
        icons: [
          {
            src: '/icon-192.png',
            sizes: '192x192',
            type: 'image/png',
          },
          {
            src: '/icon-512.png',
            sizes: '512x512',
            type: 'image/png',
          },
        ],
      },
    }),
  ],
  server: {
    proxy: {
      '/api': {
        // 127.0.0.1 avoids macOS localhost → ::1, which can hit another
        // process bound to IPv6 :8000 (Docker in this environment).
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
})
