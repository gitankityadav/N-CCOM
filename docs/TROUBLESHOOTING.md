# Troubleshooting

Run `npm run local:check` first. Logs are in `.local\services\backend.log`, `.local\services\frontend.log` and `.local\postgres\server.log`.

| What you see | What to do |
|---|---|
| `PostgreSQL 16 or newer was not found` | Install it, or set `POSTGRES_BIN` in `.env` to the folder that holds `initdb.exe` |
| `Python 3.11 or newer was not found` | Reinstall Python with **Add python.exe to PATH**, then open a new terminal |
| `Website packages are missing` | Run `npm install` |
| `Port 55432 is used by another program` | An earlier Care Compass is probably running. Stop it in its own folder, or set another `DB_PORT` |
| `Port 8000` or `5173 … is used` | Stop the other program, or change the port in `.env` |
| `The local database was made with PostgreSQL …` | Set `POSTGRES_BIN` to the version in the message |
| Python packages do not install | Check the internet connection and company proxy. Set `HTTPS_PROXY` if needed |
| `esbuild` access denied | Security software blocked the build tool. Ask IT to allow `node_modules\@esbuild` in this folder |
| Page says the server cannot be reached | Read `backend.log`, then stop and start |
| `Too many sign-in attempts` | Wait five minutes |
| Password does not work | It may have been reset or rotated. Run `backend\.venv\Scripts\python.exe backend\scripts\provision_accounts.py --rotate`, read `.local\auth\NEW_PASSWORDS.txt`, delete it, and restart |
| “Rules only” on agents | Gemini is not configured or did not answer. See System health as the administrator |
| No visits, recalls or shipments to work with | As the administrator, choose **Refresh demonstration records** |
| Grey map | Map images are blocked. Positions still work |
| Weather unavailable | Choose a “Demo” preset |
| A workflow stopped | Open it, read the reason and choose **Start again** |
| `administrator password file is missing` | The `.local\postgres` folder is incomplete. Start with a fresh database, as in LOCAL_WINDOWS_SETUP.md |

If the browser shows an old version, reload with Ctrl+F5.
