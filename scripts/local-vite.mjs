import { build, preview } from 'vite';
import { createViteConfig } from './vite-config.mjs';

// The local Windows workspace can deny esbuild access while Vite scans CJS
// dependencies in dev mode. The production build uses Rollup and avoids that
// optimizer; serve the same configured output for the managed local workflow.
process.env.NODE_ENV = 'production';
const config = createViteConfig('production');
await build(config);
const server = await preview(config);
server.printUrls();
