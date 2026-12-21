import http from 'node:http';
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// Prevent Node keep-alive socket reset (ECONNRESET) when proxying large CAD payloads to Uvicorn on Windows
const proxyAgent = new http.Agent({ keepAlive: false });

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5174,
    proxy: {
      '/api': {
        target: process.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000',
        changeOrigin: true,
        agent: proxyAgent,
        timeout: 60000,
        proxyTimeout: 60000,
      },
      '/health': {
        target: process.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000',
        changeOrigin: true,
        agent: proxyAgent,
        timeout: 15000,
        proxyTimeout: 15000,
      },
    },
  },
});
