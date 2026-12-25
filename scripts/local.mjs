/**
 * Start, check, stop and test Care Compass on one computer. Windows, macOS and Linux.
 *
 *   npm run local          prepare what is missing, start PostgreSQL, the API and the website
 *   npm run local:check    report the state of each service and integration; exit code 1 when something is not working
 *   npm run local:check -- --gemini   also send one small real request to Gemini (uses a few tokens)
 *   npm run local:stop     stop the API and the website; PostgreSQL keeps running
 *   npm run local:stop -- --all    also stop the project's PostgreSQL
 *   npm run test:backend   run the backend tests against a separate, disposable database
 *   npm run public         share the running website at a public https address through ngrok (needs a free ngrok account)
 *   npm run public -- --cloudflare   use a Cloudflare Quick Tunnel instead (no account; no uptime guarantee)
 *
 * Everything listens on 127.0.0.1. Only "npm run public" opens a public address, and only to the website:
 * the website forwards /api to the API, so neither the API port nor PostgreSQL is ever exposed.
 * Nothing here contacts git or a deployment target.
 */
import { spawn, spawnSync } from 'node:child_process'
import crypto from 'node:crypto'
import dns from 'node:dns/promises'
import fs from 'node:fs'
import net from 'node:net'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const win = process.platform === 'win32'
const local = path.join(root, '.local'), services = path.join(local, 'services'), pgRoot = path.join(local, 'postgres'), pgData = path.join(pgRoot, 'data')
const stateFile = path.join(services, 'managed.json'), envFile = path.join(root, '.env')
const ADMIN = 'care_compass_admin', TEST_DB = 'care_compass_test'
const SECRETS = /PASSWORD|SECRET|API_KEY|DATABASE_URL|CREDENTIALS/i
const [mode = 'start', ...flags] = process.argv.slice(2)

const say = text => console.log(text)
const sleep = ms => new Promise(r => setTimeout(r, ms))
class Stop extends Error {}
const fail = text => { throw new Stop(text) }

/* ---------- configuration ---------- */
function parseEnv(text) {
  const out = {}
  for (const line of text.replace(/^\uFEFF/, '').split(/\r?\n/)) {
    const m = line.match(/^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$/)
    if (!m) continue
    const v = m[2].trim(), q = v.match(/^(["'])(.*)\1/)
    out[m[1]] = q ? q[2] : v.replace(/\s+#.*$/, '')
  }
  return out
}

/** Create .env on first use, or fill placeholders. Existing values are never replaced. */
function prepareEnv() {
  let text = fs.existsSync(envFile) ? fs.readFileSync(envFile, 'utf8') : null
  const created = text === null
  if (created) text = fs.readFileSync(path.join(root, '.env.example'), 'utf8')
  const before = text
  for (const name of ['DB_PASSWORD', 'CARECOMPASS_SESSION_SECRET'])
    text = text.replace(new RegExp(`^${name}=\\s*(?:"?replace-with[^\\r\\n]*)?$`, 'm'), `${name}=${crypto.randomBytes(32).toString('hex')}`)
  if (created || text !== before) {
    fs.writeFileSync(envFile, text, { mode: 0o600 })
    say(created ? 'Created .env with new random secrets.' : 'Filled the missing secrets in .env.')
  }
  if (!created) {
    const have = parseEnv(text), example = fs.readFileSync(path.join(root, '.env.example'), 'utf8')
    const lines = example.split(/\r?\n/), add = []
    lines.forEach((line, i) => {
      const m = line.match(/^([A-Z_][A-Z0-9_]*)=/)
      if (!m || m[1] in have || SECRETS.test(m[1])) return
      const notes = []
      for (let j = i - 1; j >= 0 && lines[j].startsWith('#'); j--) notes.unshift(lines[j])
      add.push(...notes, line)
    })
    if (add.length) {
      fs.appendFileSync(envFile, `\n# Added by "npm run local" from .env.example. Existing values were not changed.\n${add.join('\n')}\n`)
      say(`Added new settings to .env: ${add.filter(l => !l.startsWith('#')).map(l => l.split('=')[0]).join(', ')}.`)
    }
  }
}
function config() {
  if (!fs.existsSync(envFile)) fail('There is no .env file yet. Run "npm run local" first.')
  const c = { ...parseEnv(fs.readFileSync(envFile, 'utf8')) }
  for (const k of ['DB_HOST', 'DB_PORT', 'DB_NAME', 'DB_USER', 'DB_PASSWORD', 'BACKEND_HOST', 'BACKEND_PORT', 'FRONTEND_HOST', 'FRONTEND_PORT', 'CARECOMPASS_SESSION_SECRET']) if (!c[k]) fail(`${k} is missing in .env.`)
  for (const k of ['DB_NAME', 'DB_USER']) if (!/^[a-z_][a-z0-9_]{0,62}$/.test(c[k])) fail(`${k} may contain only lower-case letters, digits and underscores.`)
  if (!['127.0.0.1', 'localhost', '::1'].includes(c.DB_HOST)) fail('The local commands work only with a database on this computer. Check DB_HOST in .env.')
  return c
}

/* ---------- processes ---------- */
/** On Windows npm is a .cmd file, which needs a shell; run its JavaScript directly instead. */
function npm(args, opts) {
  const cli = process.env.npm_execpath
  return cli && /\.c?js$/.test(cli) ? run(process.execPath, [cli, ...args], opts) : run(win ? 'npm.cmd' : 'npm', args, { ...opts, shell: win })
}
function run(cmd, args, { cwd = root, env = {}, quiet = true, shell = false, allow = false, input } = {}) {
  const r = spawnSync(cmd, args, { cwd, env: { ...process.env, ...env }, encoding: 'utf8', stdio: quiet ? ['pipe', 'pipe', 'pipe'] : 'inherit', windowsHide: true, shell, input, maxBuffer: 1 << 26 })
  if (!allow && (r.error || r.status !== 0)) {
    const tail = `${r.stdout || ''}\n${r.stderr || ''}\n${r.error?.message || ''}`.trim().split(/\r?\n/).slice(-12).join('\n')
    fail(`${path.basename(cmd)} ${args[0] ?? ''} failed.\n${tail}`)
  }
  return r
}
const portOpen = (port, host = '127.0.0.1') => new Promise(res => { const s = net.connect({ port: +port, host, timeout: 1500 }); s.on('connect', () => { s.destroy(); res(true) }); for (const e of ['error', 'timeout']) s.on(e, () => { s.destroy(); res(false) }) })
async function http(url, timeout = 4000) { try { const r = await fetch(url, { signal: AbortSignal.timeout(timeout) }); return { ok: r.ok, status: r.status, body: await r.text() } } catch { return { ok: false } } }
const readState = () => { try { return JSON.parse(fs.readFileSync(stateFile, 'utf8')) } catch { return null } }

/** Confirm a recorded process id still belongs to the program that was started, so a reused id is never killed. */
function isOurs(pid, name) {
  if (!pid) return false
  const r = win ? spawnSync('tasklist', ['/FI', `PID eq ${pid}`, '/FO', 'CSV', '/NH'], { encoding: 'utf8', windowsHide: true }) : spawnSync('ps', ['-p', String(pid), '-o', 'args='], { encoding: 'utf8' })
  return new RegExp(name, 'i').test(r.stdout || '')
}
function kill(pid) {
  if (win) spawnSync('taskkill', ['/PID', String(pid), '/T', '/F'], { windowsHide: true })
  else { try { process.kill(-pid, 'SIGTERM') } catch { try { process.kill(pid, 'SIGTERM') } catch { /* already gone */ } } }
}
function background(name, cmd, args, cwd, env) {
  const log = path.join(services, `${name}.log`)
  // Keep the previous run's log, so a service that stopped unexpectedly can still be diagnosed after a restart.
  try { if (fs.statSync(log).size) fs.renameSync(log, path.join(services, `${name}.prev.log`)) } catch { /* first run */ }
  const fd = fs.openSync(log, 'w')
  const child = spawn(cmd, args, { cwd, env, detached: true, stdio: ['ignore', fd, fd], windowsHide: true })
  child.on('error', () => {})
  child.unref()
  fs.closeSync(fd)
  return child.pid
}

/* ---------- prerequisites ---------- */
function postgresBin(c) {
  const exe = win ? 'initdb.exe' : 'initdb', tries = []
  if (c.POSTGRES_BIN) tries.push(c.POSTGRES_BIN)
  const versions = (base, sub) => { try { return fs.readdirSync(base).filter(v => /^\d+/.test(v)).sort((a, b) => parseFloat(b) - parseFloat(a)).map(v => path.join(base, v, sub)) } catch { return [] } }
  if (win) for (const pf of new Set([process.env.ProgramFiles, process.env.ProgramW6432, 'C:\\Program Files'].filter(Boolean))) tries.push(...versions(path.join(pf, 'PostgreSQL'), 'bin'))
  else tries.push(...versions('/usr/lib/postgresql', 'bin'), '/opt/homebrew/opt/postgresql@17/bin', '/opt/homebrew/opt/postgresql@16/bin')
  tries.push(...(process.env.PATH || '').split(path.delimiter))
  const hit = tries.find(d => d && fs.existsSync(path.join(d, exe)))
  if (!hit) fail(['PostgreSQL 16 or newer was not found.', win ? 'Install it from https://www.postgresql.org/download/windows/ and keep the default folder. The installer’s own server is not used.' : 'Install PostgreSQL 16 or newer.', 'If it is in another folder, set POSTGRES_BIN in .env to its bin folder.'].join('\n'))
  return hit
}
const venvPython = () => path.join(root, 'backend', '.venv', win ? 'Scripts/python.exe' : 'bin/python')
function python() {
  const exe = venvPython(), req = path.join(root, 'backend', 'requirements.txt'), mark = path.join(root, 'backend', '.venv', 'requirements.sha256')
  if (!fs.existsSync(exe)) {
    const options = win ? [['py', ['-3.13']], ['py', ['-3.12']], ['py', ['-3']], ['python', []]] : [['python3.13', []], ['python3.12', []], ['python3', []], ['python', []]]
    const found = options.find(([cmd, a]) => run(cmd, [...a, '-c', 'import sys;sys.exit(0 if sys.version_info>=(3,11) else 1)'], { allow: true }).status === 0)
    if (!found) fail('Python 3.11 or newer was not found. Install it from https://www.python.org/downloads/ and choose "Add python.exe to PATH".')
    say('Creating the Python environment.')
    run(found[0], [...found[1], '-m', 'venv', path.join(root, 'backend', '.venv')])
  }
  const hash = crypto.createHash('sha256').update(fs.readFileSync(req)).digest('hex')
  if (!fs.existsSync(mark) || fs.readFileSync(mark, 'utf8') !== hash) {
    say('Installing Python packages. The first time takes a few minutes.')
    run(exe, ['-m', 'pip', 'install', '--disable-pip-version-check', '-q', '-r', req])
    fs.writeFileSync(mark, hash)
  }
  return exe
}
function nodePackages() {
  // npm writes .package-lock.json last, so its absence also reveals an interrupted install.
  const complete = dir => fs.existsSync(path.join(root, dir, 'node_modules', '.package-lock.json'))
  if (!complete('.')) { say('Installing the website packages. The first time takes a few minutes.'); npm([fs.existsSync(path.join(root, 'package-lock.json')) ? 'ci' : 'install', '--no-audit', '--no-fund', '--loglevel=error']) }
  if (!complete('server')) { say('Installing the data import packages.'); npm(['--prefix', 'server', 'install', '--no-audit', '--no-fund', '--loglevel=error']) }
}

/* ---------- PostgreSQL ---------- */
const tool = (bin, name) => path.join(bin, win ? `${name}.exe` : name)
function sql(bin, c, { user = c.DB_USER, password = c.DB_PASSWORD, db = c.DB_NAME, text, file, allow } = {}) {
  return run(tool(bin, 'psql'), ['-X', '-w', '-h', c.DB_HOST, '-p', String(c.DB_PORT), '-U', user, '-d', db, '-v', 'ON_ERROR_STOP=1', '-Atq', '-f', file || '-'], { env: { PGPASSWORD: password, PGCLIENTENCODING: 'UTF8', PGSSLMODE: 'disable' }, input: file ? undefined : text, allow })
}
const adminPassword = () => { try { return fs.readFileSync(path.join(pgRoot, 'admin-password'), 'utf8').trim() } catch { return '' } }
const canConnect = (bin, c) => sql(bin, c, { text: 'SELECT 1', allow: true }).status === 0

async function startPostgres(bin, c) {
  const ours = fs.existsSync(path.join(pgData, 'PG_VERSION'))
  if (await portOpen(c.DB_PORT, c.DB_HOST)) {
    if (canConnect(bin, c) || (ours && sql(bin, c, { user: ADMIN, password: adminPassword(), db: 'postgres', text: 'SELECT 1', allow: true }).status === 0)) return
    fail(`Port ${c.DB_PORT} is used by another program, possibly an earlier copy of Care Compass. Stop that program, or set a different DB_PORT in .env.`)
  }
  if (!ours) {
    if (!win && process.getuid?.() === 0) fail('PostgreSQL does not run as root. Use a normal user account.')
    say('Creating the local database server.')
    fs.mkdirSync(pgRoot, { recursive: true })
    fs.writeFileSync(path.join(pgRoot, 'admin-password'), crypto.randomBytes(24).toString('hex'), { mode: 0o600 })
    run(tool(bin, 'initdb'), ['-D', pgData, '-U', ADMIN, '-E', 'UTF8', '--locale=C', '-A', 'scram-sha-256', `--pwfile=${path.join(pgRoot, 'admin-password')}`])
  }
  const have = fs.readFileSync(path.join(pgData, 'PG_VERSION'), 'utf8').trim(), is = run(tool(bin, 'postgres'), ['--version']).stdout.match(/(\d+)/)[1]
  if (have !== is) fail(`The local database was made with PostgreSQL ${have}, but version ${is} was found. Set POSTGRES_BIN in .env to the version ${have} bin folder.`)
  // Loopback only. "ignore" matters on Windows: the server would otherwise keep this command's output open.
  const opts = `-p ${+c.DB_PORT} -c listen_addresses=127.0.0.1${win ? '' : ` -c unix_socket_directories=''`}`
  spawnSync(tool(bin, 'pg_ctl'), ['-D', pgData, '-l', path.join(pgRoot, 'server.log'), '-o', opts, '-w', '-t', '60', 'start'], { stdio: 'ignore', windowsHide: true })
  if (!await portOpen(c.DB_PORT, c.DB_HOST)) fail(`PostgreSQL did not start. See ${path.join('.local', 'postgres', 'server.log')}.`)
}

function createDatabase(bin, c, name) {
  const admin = { user: ADMIN, password: adminPassword(), db: 'postgres' }
  if (!admin.password) fail('The database exists but its administrator password file is missing. See TROUBLESHOOTING.md.')
  const pw = c.DB_PASSWORD.replaceAll("'", "''")
  sql(bin, c, { ...admin, text: `DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='${c.DB_USER}') THEN CREATE ROLE ${c.DB_USER} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE; END IF; END $$;\nALTER ROLE ${c.DB_USER} PASSWORD '${pw}';` })
  if (!sql(bin, c, { ...admin, text: `SELECT 1 FROM pg_database WHERE datname='${name}'` }).stdout.trim()) sql(bin, c, { ...admin, text: `CREATE DATABASE ${name} OWNER ${c.DB_USER}` })
}

/** Load the schema and synthetic workbook once, then apply any new migration. Safe to repeat. */
function fillDatabase(bin, c, py) {
  const env = { DB_NAME: c.DB_NAME, DATABASE_URL: '' }
  if (sql(bin, c, { text: "SELECT to_regclass('public.hospitals') IS NOT NULL AND to_regclass('public.audit_log') IS NOT NULL" }).stdout.trim() !== 't') sql(bin, c, { file: path.join(root, 'server/sql/001_care_compass_schema.sql') })
  if (+sql(bin, c, { text: 'SELECT count(*) FROM medical_devices' }).stdout < 1) {
    say('Loading the synthetic dataset, 92,737 rows. This takes about a minute.')
    npm(['--prefix', 'server', 'run', 'db:import', '--loglevel=error'], { env })
    sql(bin, c, { file: path.join(root, 'server/sql/003_normalize_icu_capacity.sql') })
  }
  run(py, ['scripts/migrate.py'], { cwd: path.join(root, 'backend'), env })
}

/* ---------- commands ---------- */
async function status(c) {
  const [db, api, web] = await Promise.all([portOpen(c.DB_PORT, c.DB_HOST), http(`http://${c.BACKEND_HOST}:${c.BACKEND_PORT}/api/health`, 8000), http(`http://${c.FRONTEND_HOST}:${c.FRONTEND_PORT}/`)])
  return { db: db && api.ok, listening: db, api: api.ok, web: web.ok }
}
const url = c => `http://${c.FRONTEND_HOST}:${c.FRONTEND_PORT}/`

/** Integration readiness from the API: configured, reachable and operational are reported separately. */
async function readiness(c, { gemini = false } = {}) {
  const r = await http(`http://${c.BACKEND_HOST}:${c.BACKEND_PORT}/api/health/integrations${gemini ? '?probe_gemini=true' : ''}`, 40000)
  if (!r.ok) return null
  try { return JSON.parse(r.body) } catch { return null }
}
function report(d, line) {
  if (!d) { line('Integrations', false, 'the API did not report them'); return false }
  line('Database schema', d.database.operational, d.database.operational ? `${d.database.migrations_applied} migrations applied` : `pending: ${(d.database.migrations_pending || []).join(', ') || 'unknown'}`)
  line('Agent orchestration', d.orchestrator.operational, `${d.orchestrator.workflows} workflows, ${d.agents.total} agents (${d.agents.hybrid} rules + Gemini, ${d.agents.deterministic} rules only by design)`)
  const g = d.gemini
  if (!g.configured) say(`INFO  Gemini: not configured, so agents return rule-based results and say so. Missing: ${g.missing.join(', ')}. See AI_PROVIDER_CONFIGURATION.md`)
  else if (g.reachable === undefined) say(`INFO  Gemini: configured (${g.provider}, ${g.model}${g.light_model && g.light_model !== g.model ? `, light ${g.light_model}` : ''}); not tested. Add "-- --gemini" to send one test request.`)
  else line('Gemini', g.reachable, g.reachable ? `answered in ${g.latency_ms} ms (${g.provider}, ${g.model})` : `${g.provider} configured but not reachable: ${g.error_code}`)
  const w = d.weather
  if (w.provider === 'disabled') say('INFO  Weather: disabled in .env; demonstration presets only')
  else line('Weather (Open-Meteo)', w.check === 'ok', w.check === 'ok' ? `reachable, ${w.hours} forecast hours, time zone ${w.timezone}` : w.message || w.state)
  const rt = d.routing
  if (rt.provider !== 'osrm') say('INFO  Road routing: offline straight-line estimates (CARECOMPASS_ROUTING_PROVIDER=estimate)')
  else if (rt.check === 'ok') line('Road routing (OSRM)', true, `reachable, sample ${rt.sample.km} km in ${rt.sample.eta_min} min`)
  else say(`WARN  Road routing (OSRM): not reachable (${rt.last_error || rt.state}); maps and agents use labelled estimates`)
  return d.database.operational && d.orchestrator.operational
}

async function start() {
  const [major, minor] = process.versions.node.split('.').map(Number)
  if (major < 20 || (major === 20 && minor < 19) || (major === 22 && minor < 12)) fail(`Node.js 20.19, 22.12 or newer is needed. This is ${process.versions.node}.`)
  prepareEnv()
  fs.mkdirSync(services, { recursive: true })
  const c = config(), old = readState()
  let keep = {}
  if (old) {
    const s = await status(c)
    if (s.api && s.web) { say(`Care Compass is already running at ${url(c)}`); await report(await readiness(c), (l, ok, d) => say(`${ok ? 'OK    ' : 'FAIL  '}${l}: ${d}`)); return }
    // Restart only what stopped. A service on its port that this folder did not start is never touched.
    if (s.web && isOurs(old.web, 'node')) { keep = { web: old.web }; say('The website is running; restarting the API only.') }
    else if (s.api && isOurs(old.api, 'python')) { keep = { api: old.api }; say('The API is running; restarting the website only.') }
    stopManaged(keep); await sleep(1500)
  }
  const bin = postgresBin(c)
  nodePackages()
  const py = python()
  await startPostgres(bin, c)
  if (!canConnect(bin, c)) createDatabase(bin, c, c.DB_NAME)
  fillDatabase(bin, c, py)
  say(run(py, ['scripts/provision_accounts.py'], { cwd: path.join(root, 'backend') }).stdout.trim())
  for (const [k, name, part] of [['BACKEND_PORT', 'API', 'api'], ['FRONTEND_PORT', 'website', 'web']]) if (!keep[part] && await portOpen(c[k])) fail(`Port ${c[k]}, needed for the ${name}, is used by another program. Stop it, or change ${k} in .env.`)
  const base = { ...process.env, PYTHONUTF8: '1', PYTHONUNBUFFERED: '1' }, clean = Object.fromEntries(Object.entries(process.env).filter(([k]) => !SECRETS.test(k)))
  const state = { started: new Date().toISOString(), ...keep }
  if (!keep.api) state.api = background('backend', py, ['-m', 'uvicorn', 'app.main:app', '--host', c.BACKEND_HOST, '--port', String(c.BACKEND_PORT), '--no-server-header'], path.join(root, 'backend'), base)
  if (!keep.web) state.web = background('frontend', process.execPath, ['scripts/local-vite.mjs'], root, clean)
  fs.writeFileSync(stateFile, JSON.stringify(state))
  let s
  for (let i = 0; i < 90; i++) { await sleep(700); s = await status(c); if (s.api && s.web) break }
  if (!s.api || !s.web) { const name = s.api ? 'frontend' : 'backend', log = fs.readFileSync(path.join(services, `${name}.log`), 'utf8').trim().split(/\r?\n/).slice(-12).join('\n'); stopManaged(); fail(`The ${s.api ? 'website' : 'API'} did not start.\n${log}`) }
  say('\nReadiness:')
  await report(await readiness(c), (l, ok, d) => say(`${ok ? 'OK    ' : 'FAIL  '}${l}: ${d}`))
  say(['', `Care Compass is running at ${url(c)}`, 'Sign-in details: .local/auth/DEMO_PASSWORDS.md (on this computer only; user names and roles: docs/DEMO_LOGIN_CREDENTIALS.md)', 'Check it with "npm run local:check". Stop it with "npm run local:stop".'].join('\n'))
  if (!flags.includes('--no-open') && !process.env.CI) { try { const [cmd, a] = win ? ['explorer.exe', [url(c)]] : process.platform === 'darwin' ? ['open', [url(c)]] : ['xdg-open', [url(c)]]; const o = spawn(cmd, a, { detached: true, stdio: 'ignore' }); o.on('error', () => {}); o.unref() } catch { /* opening the browser is optional */ } }
}

function stopManaged(keep = {}) {
  const s = readState()
  if (!s) { say('No Care Compass service was started from this folder.'); return }
  for (const [part, pid, name, label] of [['tunnel', s.tunnel, s.tunnelName || 'cloudflared', 'Public address'], ['web', s.web, 'node', 'Website'], ['api', s.api, 'python', 'API']]) {
    if (part === 'tunnel' && !pid) continue
    if (keep[part]) continue
    if (isOurs(pid, name)) { kill(pid); say(`${label}: stopped`) } else say(`${label}: was not running`)
  }
  fs.rmSync(stateFile, { force: true })
}
async function stop() {
  stopManaged()
  if (!fs.existsSync(path.join(pgData, 'postmaster.pid'))) return
  if (!flags.includes('--all')) { say('PostgreSQL keeps running. Add "-- --all" to stop it too.'); return }
  spawnSync(tool(postgresBin(config()), 'pg_ctl'), ['-D', pgData, '-m', 'fast', '-w', 'stop'], { stdio: 'ignore', windowsHide: true })
  say(fs.existsSync(path.join(pgData, 'postmaster.pid')) ? 'PostgreSQL: could not be stopped' : 'PostgreSQL: stopped')
}
async function check() {
  const c = config(), s = await status(c), line = (l, ok, d) => say(`${ok ? 'OK    ' : 'FAIL  '}${l}: ${d}`)
  line('PostgreSQL', s.listening, `${c.DB_HOST}:${c.DB_PORT}`)
  line('API and database', s.api, `http://${c.BACKEND_HOST}:${c.BACKEND_PORT}/api/health`)
  line('Website', s.web, url(c))
  const sign = s.api ? await fetch(`http://${c.BACKEND_HOST}:${c.BACKEND_PORT}/api/command/me`).then(r => r.status).catch(() => 0) : 0
  line('Sign-in is required', sign === 401, `status ${sign}`)
  const parts = s.api ? await report(await readiness(c, { gemini: flags.includes('--gemini') }), line) : false
  if (!s.api && readState()) say('\nThe API is not running. Run "npm run local" again: it restarts only what stopped.')
  if (!s.listening || !s.api || !s.web || sign !== 401 || !parts) process.exitCode = 1
}
async function test() {
  prepareEnv()
  const c = config(), bin = postgresBin(c)
  nodePackages()
  const py = python()
  run(py, ['-m', 'pip', 'install', '--disable-pip-version-check', '-q', '-r', path.join(root, 'backend', 'requirements-dev.txt')])
  await startPostgres(bin, c)
  if (!adminPassword()) fail('Backend tests need the database server created by "npm run local".')
  say(`Preparing ${TEST_DB}. The working database is not touched.`)
  sql(bin, c, { user: ADMIN, password: adminPassword(), db: 'postgres', text: `DROP DATABASE IF EXISTS ${TEST_DB} WITH (FORCE)` })
  createDatabase(bin, c, TEST_DB)
  fillDatabase(bin, { ...c, DB_NAME: TEST_DB }, py)
  process.exitCode = run(py, ['-m', 'pytest', '-q', ...flags], { cwd: path.join(root, 'backend'), env: { DB_NAME: TEST_DB, DATABASE_URL: '' }, quiet: false, allow: true }).status ?? 1
}

/* ---------- public demonstration address ---------- */
function cloudflared() {
  const named = process.env.CLOUDFLARED_PATH
  const candidates = [named, ...(win ? [path.join(process.env['ProgramFiles(x86)'] || 'C:\\Program Files (x86)', 'cloudflared', 'cloudflared.exe'), path.join(process.env.ProgramFiles || 'C:\\Program Files', 'cloudflared', 'cloudflared.exe')] : [])].filter(Boolean)
  for (const file of candidates) if (fs.existsSync(file)) return file
  const r = spawnSync(win ? 'where' : 'which', ['cloudflared'], { encoding: 'utf8', windowsHide: true })
  const found = (r.stdout || '').split(/\r?\n/).find(Boolean)
  if (found) return found.trim()
  fail('cloudflared is not installed. Install it (winget install Cloudflare.cloudflared), or set CLOUDFLARED_PATH.')
}
/** Look the name up at the computer's own resolver and at two public ones; a new Quick Tunnel name can take a minute to appear. */
async function lookups(host) {
  const at = async servers => { const r = new dns.Resolver({ timeout: 3000, tries: 1 }); if (servers) r.setServers(servers); try { return (await r.resolve4(host)).length > 0 } catch (e) { return e.code || 'error' } }
  const system = await dns.lookup(host).then(() => true).catch(e => e.code || 'error')
  const [cloudflare, google] = await Promise.all([at(['1.1.1.1']), at(['8.8.8.8'])])
  return { system, cloudflare, google }
}
async function cloudflarePublic() {
  const c = config(), s = await status(c), state = readState()
  if (!state || !s.api || !s.web) fail('Start Care Compass first with "npm run local".')
  if (!(c.FRONTEND_ALLOWED_HOSTS || '').split(',').some(h => h.trim() === '.trycloudflare.com'))
    fail('Add ".trycloudflare.com" to FRONTEND_ALLOWED_HOSTS in .env, then run "npm run local:stop" and "npm run local".')
  // The website must answer a tunnel host name and forward /api; otherwise a visitor would see an error page.
  const probe = await fetch(`${url(c)}api/health`, { headers: { Host: 'probe.trycloudflare.com' }, signal: AbortSignal.timeout(8000) }).then(r => r.status).catch(() => 0)
  if (probe !== 200) fail(`The running website does not yet forward /api for a tunnel address (status ${probe}). Run "npm run local:stop" and then "npm run local" to restart it with the current settings.`)
  const bin = cloudflared(), clean = Object.fromEntries(Object.entries(process.env).filter(([k]) => !SECRETS.test(k)))
  const pid = background('tunnel', bin, ['tunnel', '--no-autoupdate', '--url', url(c).replace(/\/$/, '')], root, clean)
  const log = path.join(services, 'tunnel.log')
  let address = ''
  for (let i = 0; i < 60 && !address; i++) { await sleep(1000); address = (fs.readFileSync(log, 'utf8').match(/https:\/\/[a-z0-9-]+\.trycloudflare\.com/) || [''])[0] }
  if (!address) { kill(pid); fail(`Cloudflare did not issue an address within a minute.\n${fs.readFileSync(log, 'utf8').trim().split(/\r?\n/).slice(-8).join('\n')}`) }
  fs.writeFileSync(stateFile, JSON.stringify({ ...readState(), tunnel: pid, tunnelName: 'cloudflared', publicUrl: address }))
  say(`Cloudflare issued ${address}\nWaiting until the name resolves and the site answers through it...`)
  const host = new URL(address).hostname
  let seen = {}, works = false
  for (let i = 0; i < 24 && !works; i++) {
    seen = await lookups(host)
    if (seen.cloudflare === true || seen.system === true) {
      const r = await fetch(`${address}/api/health`, { signal: AbortSignal.timeout(10000) }).then(async r => ({ status: r.status, body: await r.text() })).catch(e => ({ status: 0, body: e.cause?.code || e.message }))
      works = r.status === 200 && r.body.includes('"database":"connected"')
    }
    if (!works) await sleep(5000)
  }
  const mark = v => v === true ? 'resolves' : `not yet (${v})`
  say(`Name lookup: this computer ${mark(seen.system)}, Cloudflare 1.1.1.1 ${mark(seen.cloudflare)}, Google 8.8.8.8 ${mark(seen.google)}`)
  if (works) say(`\nCare Compass is shared at ${address}\nThe site and its API were reached through that address. Anyone with the link can open the sign-in page, so share it only with the audience and stop sharing after the demonstration with "npm run local:stop".`)
  else if (seen.cloudflare === true && seen.system !== true) say(`\nThe address works on the public internet, but this computer's DNS server still answers that the name does not exist (it may have cached the first, too-early answer, or the network may block trycloudflare.com). Others can open ${address}. On this computer: run "ipconfig /flushdns" or use DNS 1.1.1.1. The tunnel keeps running; stop it with "npm run local:stop".`)
  else say(`\nThe tunnel is running but ${address} did not answer yet. Cloudflare's log is in .local/services/tunnel.log. Stop it with "npm run local:stop".`)
  if (!works) process.exitCode = 1
}

function ngrokBin() {
  const named = process.env.NGROK_PATH, links = path.join(process.env.LOCALAPPDATA || '', 'Microsoft', 'WinGet', 'Links', 'ngrok.exe')
  for (const file of [named, win && links].filter(Boolean)) if (fs.existsSync(file)) return file
  const r = spawnSync(win ? 'where' : 'which', ['ngrok'], { encoding: 'utf8', windowsHide: true })
  const found = (r.stdout || '').split(/\r?\n/).find(Boolean)
  if (found) return found.trim()
  if (win) {
    const pkgs = path.join(process.env.LOCALAPPDATA || '', 'Microsoft', 'WinGet', 'Packages')
    const dir = fs.existsSync(pkgs) && fs.readdirSync(pkgs).find(d => d.startsWith('Ngrok.Ngrok'))
    if (dir && fs.existsSync(path.join(pkgs, dir, 'ngrok.exe'))) return path.join(pkgs, dir, 'ngrok.exe')
  }
  fail('ngrok is not installed. Install it with "winget install Ngrok.Ngrok", or set NGROK_PATH.')
}
const hostAllowed = (c, host) => (c.FRONTEND_ALLOWED_HOSTS || '').split(',').map(h => h.trim()).filter(Boolean).some(h => h.startsWith('.') ? host.endsWith(h) : host === h)

/**
 * Share the website through ngrok. Only the website port is forwarded; it passes /api to the API on this computer,
 * so the API port and PostgreSQL stay private. The ngrok sign-in token stays in ngrok's own configuration file
 * (set once with "ngrok config add-authtoken"); this script never reads or prints it.
 */
async function ngrokPublic() {
  const c = config(), s = await status(c)
  if (!readState() || !s.api || !s.web) fail('Start Care Compass first with "npm run local".')
  const bin = ngrokBin(), clean = Object.fromEntries(Object.entries(process.env).filter(([k]) => !SECRETS.test(k) && !/TOKEN/i.test(k)))
  const args = ['http', url(c).replace(/\/$/, ''), '--log', 'stdout', '--log-format', 'json', '--inspect=false']
  if (c.NGROK_DOMAIN) args.push('--url', c.NGROK_DOMAIN)
  const pid = background('tunnel', bin, args, root, clean)
  const log = path.join(services, 'tunnel.log')
  let address = '', problem = ''
  for (let i = 0; i < 40 && !address && !problem; i++) {
    await sleep(750)
    const text = fs.existsSync(log) ? fs.readFileSync(log, 'utf8') : ''
    address = (text.match(/"url":"(https:\/\/[^"]+)"/) || [])[1] || ''
    const err = text.split(/\r?\n/).map(l => { try { return JSON.parse(l) } catch { return null } }).find(l => l && (l.lvl === 'crit' || (l.lvl === 'eror' && /ERR_NGROK|authentication|session/i.test(l.err || l.msg || ''))))
    if (err) problem = String(err.err || err.msg)
    if (!isOurs(pid, 'ngrok') && !address) problem ||= text.trim().split(/\r?\n/).slice(-3).join('\n') || 'ngrok exited'
  }
  if (!address) {
    kill(pid)
    if (/4018|authtoken|authentication/i.test(problem)) fail('ngrok needs your sign-in token once. Sign in at https://dashboard.ngrok.com/get-started/your-authtoken, then run in this terminal:\n  ngrok config add-authtoken <your token>\nThe token is stored in ngrok\'s own settings file, not in this project. Then run "npm run public" again.')
    fail(`ngrok did not start: ${problem.replace(/[A-Za-z0-9_]{30,}/g, '<hidden>').slice(0, 400)}`)
  }
  const host = new URL(address).hostname
  if (!hostAllowed(c, host)) { kill(pid); fail(`Add "${host}" (or ".${host.split('.').slice(-2).join('.')}") to FRONTEND_ALLOWED_HOSTS in .env, then run "npm run local:stop" and "npm run local".`) }
  fs.writeFileSync(stateFile, JSON.stringify({ ...readState(), tunnel: pid, tunnelName: 'ngrok', publicUrl: address }))
  // Checked from outside: these requests leave this computer, reach ngrok's servers and come back through the tunnel.
  const skip = { 'ngrok-skip-browser-warning': '1' }
  let health = {}, page = 0, me = 0
  for (let i = 0; i < 10; i++) {
    health = await fetch(`${address}/api/health`, { headers: skip, signal: AbortSignal.timeout(10000) }).then(async r => ({ status: r.status, body: await r.text() })).catch(e => ({ status: 0, body: e.cause?.code || e.message }))
    if (health.status === 200) break
    await sleep(2000)
  }
  page = await fetch(`${address}/`, { headers: skip, signal: AbortSignal.timeout(10000) }).then(r => r.status).catch(() => 0)
  me = await fetch(`${address}/api/command/me`, { headers: skip, signal: AbortSignal.timeout(10000) }).then(r => r.status).catch(() => 0)
  const integrations = await fetch(`${address}/api/health/integrations`, { headers: skip, signal: AbortSignal.timeout(10000) }).then(r => r.status).catch(() => 0)
  const line = (l, ok, d) => say(`${ok ? 'OK    ' : 'FAIL  '}${l}: ${d}`)
  line('Website through the public address', page === 200, `status ${page}`)
  line('API through the public address', health.status === 200 && health.body.includes('"database":"connected"'), `status ${health.status}`)
  line('Sign-in still required', me === 401, `status ${me}`)
  line('Internal readiness report stays private', integrations === 404, `status ${integrations}`)
  const works = page === 200 && health.status === 200 && me === 401 && integrations === 404
  say(works
    ? `\nCare Compass is shared at ${address}\nVisitors on the free ngrok plan first see an ngrok notice page; they press "Visit Site" once.\nStop sharing with "npm run local:stop" (stops the public address, the website and the API).`
    : `\nThe public address ${address} is not working yet. ngrok's log is in .local/services/tunnel.log. Stop it with "npm run local:stop".`)
  if (!works) process.exitCode = 1
}

async function publicUrl() {
  const state = readState()
  if (state?.tunnel && isOurs(state.tunnel, state.tunnelName || 'cloudflared') && state.publicUrl) { say(`Already shared at ${state.publicUrl}\nStop sharing with "npm run local:stop".`); return }
  return flags.includes('--cloudflare') ? cloudflarePublic() : ngrokPublic()
}

try { await ({ start, stop, check, test, public: publicUrl }[mode] || (() => fail(`Unknown command: ${mode}`)))() } catch (e) { console.error(e instanceof Stop ? `\n${e.message}` : e); process.exitCode = 1 }
