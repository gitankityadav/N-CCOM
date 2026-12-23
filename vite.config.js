import { defineConfig } from 'vite';
import { createViteConfig } from './scripts/vite-config.mjs';

export default defineConfig(({ mode }) => createViteConfig(mode));
