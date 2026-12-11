import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/auth': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
      '/preferences': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
      '/recommendations': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
      '/exports': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
      '/youtube': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
      '/playlists': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
        // 브라우저가 페이지(HTML)를 요청하면 프록시하지 않고 React가 처리
        bypass: (req) =>
          req.headers.accept?.includes('text/html') ? '/index.html' : undefined,
      },
      '/report': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
});