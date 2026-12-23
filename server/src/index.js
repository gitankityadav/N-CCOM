import { config } from './config.js';
import { createApp } from './app.js';

// Authenticated gateway only: all /api traffic is forwarded to FastAPI.
// The former unauthenticated direct-database API was retired in M1; see app.js.
const app = createApp({ apiHost: config.apiHost, corsOrigins: config.corsOrigins });
app.listen(config.nodePort, config.nodeHost, () => console.log(`Care Compass gateway listening on ${config.nodeHost}:${config.nodePort}; forwarding /api to ${config.apiHost}`));
