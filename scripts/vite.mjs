import { build, createServer, preview } from 'vite';
import { createViteConfig } from './vite-config.mjs';

const command = process.argv[2];
if (!['dev', 'build', 'preview'].includes(command)) throw new Error('Usage: node scripts/vite.mjs <dev|build|preview>');
if (command === 'build') process.env.NODE_ENV = 'production';
const mode = command === 'build' ? 'production' : 'development';
const config = createViteConfig(mode);

if (command === 'dev') {
  const server = await createServer(config);
  await server.listen();
  server.printUrls();
} else if (command === 'build') {
  await build(config);
} else {
  const server = await preview(config);
  server.printUrls();
}
