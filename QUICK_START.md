# Quick start

For a developer on Windows who has never seen NCCOM.

## 1. Install three programs (once)

| Program | Version | Download |
|---|---|---|
| Node.js | 22.12 or newer (20.19+ also works) | https://nodejs.org |
| Python | 3.11 or newer. Tick **Add python.exe to PATH** | https://www.python.org/downloads/ |
| PostgreSQL | 16 or newer. Keep the default install folder | https://www.postgresql.org/download/windows/ |

The PostgreSQL installer's own database server is not used. NCCOM creates a private one inside the project folder.

## 2. Get the project

Download the ZIP from GitHub (**Code → Download ZIP**) or clone it, extract it, and open the folder in VS Code (**File → Open Folder**).

## 3. Run one command

Open a terminal in VS Code (**Terminal → New Terminal**) or PowerShell in the project folder and run:

```powershell
npm.cmd run local
```

(`npm run local` works too; `npm.cmd` avoids PowerShell's script-execution policy blocking `npm.ps1`.)

The first run takes a few minutes. It:

1. checks Node.js, Python and PostgreSQL;
2. creates `.env` from `.env.example` with new random secrets;
3. installs the website and Python packages;
4. creates a private PostgreSQL server in `.local\postgres` (port 55432, this computer only);
5. creates the database, loads the schema and the synthetic dataset (about 92,700 rows), and applies the migrations;
6. creates the demonstration accounts with new random passwords;
7. starts the API (port 8000) and the website (port 5173), checks they answer, and reports each integration;
8. opens http://127.0.0.1:5173 in your browser.

Later runs take seconds. Running it again never deletes data.

## 4. Sign in

User names and roles: [docs/DEMO_LOGIN_CREDENTIALS.md](docs/DEMO_LOGIN_CREDENTIALS.md).
Passwords: `.local\auth\DEMO_PASSWORDS.md`, created on your computer by the first run and never committed.

## 5. Stop

```powershell
npm run local:stop            # stops the API and the website
npm run local:stop -- --all   # also stops the private PostgreSQL server
```

## Optional: turn on Gemini

Everything works without a Google key: agents then use their rules and say "Rules only". To use Gemini, see [AI_PROVIDER_CONFIGURATION.md](AI_PROVIDER_CONFIGURATION.md).

Problems: [TROUBLESHOOTING.md](TROUBLESHOOTING.md).
