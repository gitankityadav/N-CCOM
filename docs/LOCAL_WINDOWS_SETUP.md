# Windows setup

> Tested on Windows 11, including from a freshly extracted ZIP. If a step fails, [TROUBLESHOOTING.md](../TROUBLESHOOTING.md) covers the likely causes. The shorter guide is [QUICK_START.md](../QUICK_START.md).

## Install once

| Program | Version | Note |
|---|---|---|
| [Node.js](https://nodejs.org) | 22.12 or newer, or 20.19 | Includes npm |
| [Python](https://www.python.org/downloads/) | 3.11 or newer; tested with 3.13 | Tick **Add python.exe to PATH** |
| [PostgreSQL](https://www.postgresql.org/download/windows/) | 16 or newer; tested with 16 | Keep the default folder. Only its programs are used, not the server it installs |

Allow about 1 GB of free space.

## Start

1. Extract the ZIP to a short path, such as `C:\CareCompass`.
2. In PowerShell, in that folder:

   ```powershell
   npm run local
   ```

   One command: it installs the website and Python packages itself.

3. Sign in with an account from DEMO_LOGIN_CREDENTIALS.md. Its password is in `.local/auth/DEMO_PASSWORDS.md`, which the first start creates on your computer.

`npm run local` does this, and skips what is already done:

1. creates `.env` with random secrets,
2. installs Python and import packages,
3. creates a private PostgreSQL server in `.local\postgres`, for this computer only,
4. creates the database, loads the dataset and applies migrations,
5. installs the demonstration accounts,
6. starts the API and website in the background and opens the browser.

## Check and stop

```powershell
npm run local:check
npm run local:stop
npm run local:stop -- --all
```

The last command also stops PostgreSQL. Your data stays in `.local`.

## Settings

All settings are in `.env`. Restart after a change.

| Setting | Default |
|---|---|
| `DB_PORT`, `BACKEND_PORT`, `FRONTEND_PORT` | 55432, 8000, 5173 |
| `POSTGRES_BIN` | Blank: finds the newest installed version |
| Gemini | See [AI_PROVIDER_CONFIGURATION.md](../AI_PROVIDER_CONFIGURATION.md) |

## Start again with a fresh database

This deletes all local data of this application:

```powershell
npm run local:stop -- --all
Remove-Item -Recurse -Force .local
npm run local
```

## Original PowerShell scripts

They are kept as `npm run local:ps`, `local:ps:stop` and `local:ps:check`. Do not mix them with the commands above.
