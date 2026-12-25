import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { describe, it } from 'node:test'
import { fileURLToPath } from 'node:url'
import path from 'node:path'
import { H6_REFRESH_WARNING, h6DecisionConfirmation } from '../../src/utils/h6Decision.js'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..')
const read = file => readFileSync(path.join(root, file), 'utf8')
const appSource = read('src/App.jsx')
const h6Source = read('src/components/H6NurseAgent.jsx')
const loginSource = read('src/components/Login.jsx')

function appComponentBody() {
  const start = appSource.indexOf('function App(')
  assert.ok(start > 0, 'App component not found')
  return appSource.slice(start)
}

describe('M1.1 IoT device page lifecycle', () => {
  it('route-level returns in App come after every hook', () => {
    const body = appComponentBody()
    const routeReturn = body.indexOf("if(window.location.pathname==='/patient'||(window.location.pathname==='/iot-device'&&user))return <IoTDevicePage/>")
    assert.ok(routeReturn > 0, 'IoT route return missing')
    const hookCalls = [...body.matchAll(/\buse(State|Effect|Memo|Ref|Callback)\(/g)].map(m => m.index)
    assert.ok(hookCalls.length > 10)
    assert.ok(hookCalls.every(index => index < routeReturn), 'a hook is called after a conditional return, so a session change can crash the page')
  })

  it('bedside message polling waits for this patient\'s QR token', () => {
    assert.match(appSource, /if\(!patientId\|\|!iotToken\|\|iotTokenPatientId!==patientId\)return;try\{const q=new URLSearchParams\(\{patient_id:patientId,iot_token:iotToken\}\)/)
    assert.doesNotMatch(appSource, /if\(iotToken\)q\.set\('iot_token',iotToken\)/)
  })
})

describe('M1.1 H6 decision confirmation', () => {
  const candidate = { nurse_name: 'Olivia Garcia', nurse_id: 'NUR00347' }

  it('names the nurse and patient for approvals and rejections', () => {
    assert.equal(h6DecisionConfirmation('approve', candidate, 'Casey Harris'),
      'Assignment approved and saved: Olivia Garcia (NUR00347) is now the assigned nurse for Casey Harris.')
    assert.equal(h6DecisionConfirmation('reject', candidate, 'Casey Harris'),
      'Recommendation rejected: Olivia Garcia (NUR00347) was not assigned to Casey Harris. The decision is recorded in the audit trail.')
    assert.throws(() => h6DecisionConfirmation('maybe', candidate, 'Casey Harris'))
  })

  it('the confirmation is set after the refresh and never on failure', () => {
    const decide = h6Source.slice(h6Source.indexOf('async function decide('), h6Source.indexOf('return <section className="panel h6-agent-panel">'))
    const failure = decide.indexOf('} catch (e) {')
    const confirmation = decide.indexOf('confirmation = h6DecisionConfirmation(')
    const reload = decide.indexOf('await loadRecommendations({ preserveStatus: true })')
    const shown = decide.indexOf('setMessage(confirmation + refreshWarning)')
    assert.ok(confirmation > 0 && confirmation < failure, 'confirmation must only be built after response.ok')
    assert.match(decide.slice(failure, decide.indexOf('return', failure) + 6), /setError\(/)
    assert.doesNotMatch(decide.slice(failure, decide.indexOf('return', failure)), /setMessage\(confirmation/)
    assert.ok(reload > failure && shown > reload, 'confirmation must be shown after the ranking refresh')
    assert.match(h6Source, /if \(!preserveStatus\) setMessage\(''\)/)
    assert.ok(H6_REFRESH_WARNING.includes('reload'))
  })
})

describe('M1.1 login page', () => {
  it('shows no demo credentials', () => {
    assert.doesNotMatch(loginSource, /demo:/i)
    assert.doesNotMatch(loginSource, /Password\s+\S+@\S+/)
  })
})

describe('M1.1 role module map', () => {
  const policy = JSON.parse(read('shared/access-policy.json'))
  const mapSource = appSource.match(/const access=(\{[^\r\n]*\})\r?\n/)[1]
  const access = Function(`return (${mapSource})`)()

  it('gives every policy role an explicit module list', () => {
    // Personas on the command platform use its own screens. Only these two of them can also open the classic view.
    const classic = role => !policy.capabilities.command_center.includes(role) || ['Head Nurse', 'Administrator'].includes(role)
    for (const role of Object.keys(policy.table_read).filter(classic)) {
      assert.ok(Array.isArray(access[role]) && access[role].length, `missing modules for ${role}`)
    }
  })

  it('never falls back to Administrator modules for an unmapped role', () => {
    assert.doesNotMatch(appSource, /\|\|access\.Administrator/)
    assert.match(appSource, /const allowedTabs=role=>access\[role\]\|\|\[\]/)
    assert.doesNotMatch(appSource, /access\[u\.role\]\[0\]/)
  })

  it('keeps Clinical Dispatcher modules within its read policy', () => {
    const reads = new Set(policy.table_read['Clinical Dispatcher'])
    assert.ok(reads.has('patients') && reads.has('logistics_shipments') && reads.has('resilience_alerts'))
    assert.ok(policy.capabilities.automation_read.includes('Clinical Dispatcher'))
    assert.deepEqual(access['Clinical Dispatcher'], ['logistics', 'patients', 'automation', 'resilience'])
  })
})
