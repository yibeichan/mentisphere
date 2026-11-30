// SPDX-License-Identifier: Apache-2.0
import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'
import path from 'path'
import { mentiData } from './dev/mentiDataPlugin'

export default defineConfig({
  plugins: [react(), mentiData()],
  resolve: {
    // The workspace declares three 0.158 but npm also hoists a newer three for the peer dependency of
    // react-three-fiber; one copy must serve the app and the renderer, or objects built in the app
    // (geometries, attributes) are handed to a renderer of another version.
    dedupe: ['three'],
    alias: {
      '@': path.resolve(__dirname, './src'),
    },
  },
  test: {
    include: ['src/**/*.test.ts', 'dev/**/*.test.ts'],
  },
  server: {
    host: '127.0.0.1',
    port: 3000,
    proxy: {
      '/api': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
    },
  },
})
