# Environment configuration

All settings live in one `.env` file at the project root. `npm run local` creates it from [.env.example](.env.example) and fills `DB_PASSWORD` and `CARECOMPASS_SESSION_SECRET` with random values. `.env` is git-ignored: never commit it, never put secrets in a `VITE_*` variable (those reach the browser; the build refuses secret-like `VITE_` names).

For a local demonstration you do not need to change anything.

## Database

| Variable | Default | Meaning |
|---|---|---|
| `DB_HOST` | `127.0.0.1` | Database host. The local commands accept only this computer |
| `DB_PORT` | `55432` | Port of the private PostgreSQL server |
| `DB_NAME` | `care_compass_local` | Working database |
| `DB_USER` | `care_compass_app` | Application role (no administrator rights) |
| `DB_PASSWORD` | random | Generated on first run |
| `DATABASE_URL` | blank | Optional full URL; must match the values above |
| `PGSSLMODE` | `disable` | `require` or stronger for any non-local database |
| `CARECOMPASS_LOCAL_DATABASE_ONLY` | `true` | Refuse to start against any other database |
| `POSTGRES_BIN` | blank | Folder with `initdb.exe`, if PostgreSQL is not in the default place |

## Processes and network

| Variable | Default | Meaning |
|---|---|---|
| `NODE_ENV` | `development` | `production` turns off demo accounts and the patient simulator |
| `BACKEND_HOST`, `BACKEND_PORT` | `127.0.0.1`, `8000` | API address |
| `FRONTEND_HOST`, `FRONTEND_PORT` | `127.0.0.1`, `5173` | Website address |
| `NODE_HOST`, `NODE_PORT` | `127.0.0.1`, `4000` | Optional Express gateway (not started by `npm run local`) |
| `LOCAL_CHECK_HOST` | `127.0.0.1` | Host used by the checks |
| `VITE_API_URL` | blank | Blank = the website forwards `/api` to the API (recommended). An absolute URL only if the API has its own public address |
| `FRONTEND_ALLOWED_HOSTS` | ngrok/Cloudflare domains | Extra host names the website accepts (for `npm run public`) |
| `NGROK_DOMAIN` | blank | Optional fixed ngrok domain |
| `VITE_QR_LAN_HOST` | blank | LAN address printed in bedside QR codes |
| `CORS_ORIGINS` | blank | Extra browser origins allowed to call the API directly |

## Sessions and safety

| Variable | Default | Meaning |
|---|---|---|
| `CARECOMPASS_SESSION_SECRET` | random | Signs sign-in tokens. At least 32 characters |
| `CARECOMPASS_SESSION_HOURS` | `8` | Sign-in lifetime, 1 to 24 |
| `CARECOMPASS_MAX_BODY_BYTES` | `1000000` | Largest request body |
| `CARECOMPASS_DEMO_ACCOUNTS` | `auto` | `auto`: demo sign-in only with the local database; `disabled`; `enabled` (refused in production) |
| `CARECOMPASS_DEMO_ACCOUNTS_FILE` | blank | Hashed account file; default `.local/auth/demo-accounts.json` |
| `CARECOMPASS_ENABLE_PATIENT_SIMULATOR` | `true` | Old `/patient` simulator; always off in production |
| `CARECOMPASS_ENABLE_AUTOMATION_SCHEDULER` | `false` | Background automation of the original API |

## External services

| Variable | Default | Meaning |
|---|---|---|
| `CARECOMPASS_WEATHER_PROVIDER` | `open-meteo` | Live forecast from Open-Meteo (free, no key; sends only city-zone coordinates). `disabled` = demonstration presets only. Weather is never invented: if the service fails, the screen says so and offers a clearly labelled preset |
| `CARECOMPASS_ROUTING_PROVIDER` | `osrm` | Road distance and drive time from OSRM. `estimate` = offline straight line × 1.25. Every distance is labelled with its source |
| `CARECOMPASS_OSRM_URL` | public demo server | Use your own OSRM server in production |

## AI providers

See [AI_PROVIDER_CONFIGURATION.md](AI_PROVIDER_CONFIGURATION.md) for the full explanation.

| Variable | Default | Meaning |
|---|---|---|
| `CARECOMPASS_ENABLE_GEMINI` | `true` | Master switch for Gemini reasoning |
| `GOOGLE_GENAI_USE_VERTEXAI` | `false` | `false` = Gemini Developer API, `true` = Vertex AI |
| `GEMINI_API_KEY` | blank | Gemini Developer API key (Google AI Studio). Server-side only |
| `VERTEX_API_KEY` | blank | Vertex AI express-mode key from the Vertex project. Blank falls back to `GEMINI_API_KEY` |
| `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION` | blank | Only for Vertex AI with Application Default Credentials. Leave blank for express mode |
| `GEMINI_MODEL` | `gemini-3.8-flash` | Model for standard agents. `gemini-3.5-flash-lite` is cheaper and was more available during testing |
| `GEMINI_MODEL_LIGHT` | blank | Optional cheaper model for simple agents |
| `GEMINI_PRICE_INPUT_PER_MTOK`, `GEMINI_PRICE_OUTPUT_PER_MTOK` | `0` | Optional prices for the cost estimate on System health |
| `CARECOMPASS_AI_MAX_CALLS_PER_MINUTE` | `20` | Process-wide Gemini call budget |
| `CARECOMPASS_AI_TIMEOUT_SECONDS` | `30` | Per-call timeout |
| `CARECOMPASS_H1_MODE` | `vertex` | H1 uses the configured provider; `mock` only for synthetic testing, refused in production |
| `OPENAI_API_KEY`, `OPENAI_MODEL` | blank | Optional; used only by the original classic-view features |
| `SARAH_COPILOT_*` | see template | Limits of Sarah's short-lived conversation context |

After changing `.env`, restart: `npm run local:stop` then `npm run local`.
