import { defineConfig } from 'astro/config';
import react from '@astrojs/react';

// In development `astro dev` serves the pages on :4321 and forwards API/media calls
// to Flask on :5000, so the browser sees ONE origin (cookies just work).
// Do not add `changeOrigin: true` - the backend's same-origin check compares Origin and Host.
const flask = { target: 'http://127.0.0.1:5000' , changeOrigin: false };

export default defineConfig({
  integrations: [react()],
  vite: {
    server: { proxy: { '/api': flask, '/media': flask } },
  },
});
