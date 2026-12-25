# Troubleshooting

Run `npm run local:check` first. Logs: `.local\services\backend.log`, `.local\services\frontend.log` and `.local\postgres\server.log`. The previous run's logs are kept as `*.prev.log`.

## Starting

| What you see | What to do |
|---|---|
| `Node.js 20.19, 22.12 or newer is needed` | Install a current Node.js LTS and open a new terminal |
| `PostgreSQL 16 or newer was not found` | Install it, or set `POSTGRES_BIN` in `.env` to the folder that holds `initdb.exe` |
| `Python 3.11 or newer was not found` | Reinstall Python with **Add python.exe to PATH**, then open a new terminal |
| `npm ci failed` / Python packages do not install | Check the internet connection and company proxy (`set HTTPS_PROXY=...`), then run `npm run local` again |
| `Port 55432 is used by another program` | Another NCCOM copy is probably running. Run `npm run local:stop -- --all` in that copy's folder, or set another `DB_PORT` |
| `Port 8000` or `5173 ... is used` | Stop the other program, or change `BACKEND_PORT` / `FRONTEND_PORT` in `.env` |
| `The local database was made with PostgreSQL ...` | Set `POSTGRES_BIN` to the version in the message |
| `administrator password file is missing` | `.local\postgres` is incomplete. Start with an empty database, see [DATABASE_SETUP.md](DATABASE_SETUP.md) |
| `esbuild` access denied | Security software blocked the build tool. Ask IT to allow `node_modules\@esbuild` in this folder |
| `The API did not start` | Read the lines printed under it and `.local\services\backend.log` |

## Using

| What you see | What to do |
|---|---|
| Page says the server cannot be reached | Run `npm run local:check`; read `backend.log`; then `npm run local` again (it restarts only what stopped) |
| Password does not work | Passwords are in `.local\auth\DEMO_PASSWORDS.md`. To issue new ones: `backend\.venv\Scripts\python.exe backend\scripts\provision_accounts.py --rotate`, then restart |
| `Too many sign-in attempts` | Wait five minutes |
| "Rules only" on agents | Gemini is not configured, out of budget, or did not answer. See **System health** as the administrator and [AI_PROVIDER_CONFIGURATION.md](AI_PROVIDER_CONFIGURATION.md) |
| Gemini `403 ... API has not been used in project N` | The key's project does not have the Vertex AI API enabled, or the key is from another project |
| Gemini `503` / overloaded | The model is busy. Try again, or choose `GEMINI_MODEL=gemini-3.5-flash-lite` |
| No visits, recalls or shipments to work with | As the administrator, choose **Refresh demonstration records** |
| A workflow says "already running for the same subject" | Open Task flow and finish or reject the earlier run first. This guard prevents duplicates |
| Grey map | Map images are blocked by the network. Positions and distances still work |
| Weather unavailable | Open-Meteo did not answer in time. The screen says so; choose a clearly labelled demonstration preset or try again in a minute |
| Distances say "estimate" | OSRM did not answer, or `CARECOMPASS_ROUTING_PROVIDER=estimate` |
| A workflow stopped | Open it, read the reason and choose **Start again** |
| The browser shows an old version | Reload with Ctrl+F5 |

## Stopping

`npm run local:stop` stops the API and website that this folder started; `-- --all` also stops PostgreSQL. It never stops programs it did not start.
