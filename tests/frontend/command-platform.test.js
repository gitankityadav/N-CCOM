import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..')
const read = f => fs.readFileSync(path.join(root, f), 'utf8')
const policy = JSON.parse(read('shared/access-policy.json'))
const files = fs.readdirSync(path.join(root, 'src/command'), { recursive: true }).filter(f => /\.jsx?$/.test(f)).map(f => `src/command/${f.replaceAll('\\', '/')}`)
const all = files.map(read).join('\n')
const nav = read('src/command/nav.js'), app = read('src/command/CommandApp.jsx')

test('every screen a role may open has a menu entry and a view', () => {
  const ids = [...new Set(Object.values(policy.screens).flat())]
  assert.equal(ids.length, 40)
  for (const id of ids) {
    assert.match(nav, new RegExp(`['\\s]${id}'?: \\[`), `${id} has no menu entry`)
    assert.match(app, new RegExp(`['\\s]${id}'?: at\\(`), `${id} has no view`)
  }
})
test('every persona has a home it may open, and the six personas differ', () => {
  for (const [role, p] of Object.entries(policy.personas)) assert.ok(policy.screens[role].includes(p.home), role)
  assert.equal(new Set(Object.values(policy.personas).map(p => p.home)).size, Object.keys(policy.personas).length)
  assert.equal(new Set(Object.values(policy.screens).map(s => [...s].sort().join())).size, Object.keys(policy.screens).length)
})
test('there is one sign-in form and no CARE/DEVICE switch', () => {
  assert.equal((all.match(/type="password"|\? 'text' : 'password'/g) || []).length, 1)
  assert.doesNotMatch(all, /CARE\s*\/\s*DEVICE|switchDomain|setDomain/)
})
test('the browser code holds no password, key or unsafe HTML', () => {
  assert.doesNotMatch(all, /dangerouslySetInnerHTML|innerHTML\s*=|eval\(/)
  assert.doesNotMatch(all, /AIza[0-9A-Za-z_-]{20,}|BEGIN (RSA |EC )?PRIVATE KEY|carecompass\.demo/)
})
test('buttons act: no empty handler, dead link or placeholder text', () => {
  assert.doesNotMatch(all, /onClick=\{\(\) => \{\s*\}\}|href="#"|coming soon|lorem ipsum|TODO|FIXME/i)
})
test('agent activity is never simulated in the browser', () => {
  assert.doesNotMatch(all, /Math\.random/)
})
test('explain mode has a brief for every screen and every persona scope', () => {
  const help = read('src/command/explain.js')
  const screens = help.slice(help.indexOf('export const SCREEN_HELP'), help.indexOf('/** Header, side bar'))
  for (const id of new Set(Object.values(policy.screens).flat())) assert.match(screens, new RegExp(`['\\s]${id}'?: \\[`), `${id} has no explain text`)
  const scopes = help.slice(help.indexOf('export const EXPLAIN'), help.indexOf('/** Purpose'))
  for (const p of Object.values(policy.personas)) assert.match(scopes, new RegExp(`\\b${p.scope}: '`), `${p.scope} has no explain text`)
  assert.match(app, /data-explain="explain"/)
  assert.doesNotMatch(app, /panel === 'explain'/)  // the old static panel is replaced by explain mode
})
test('Sarah shows each care agent as it is engaged and links to the patient', () => {
  const sarah = read('src/command/Sarah.jsx')
  assert.match(sarah, /stream\('\/sarah\/run\/stream'/)
  assert.match(sarah, /StatusCard/)
  assert.match(read('src/command/screens/care.jsx'), /params\?\.patient/)
})
