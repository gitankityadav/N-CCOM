import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { describe, it } from 'node:test'
import { fileURLToPath } from 'node:url'
import path from 'node:path'
import { canExecuteScenario, isH6EligiblePatient, recordUpdatePayload } from '../../src/utils/accessPolicy.js'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..')
const policy = JSON.parse(readFileSync(path.join(root, 'shared/access-policy.json'), 'utf8'))
const appSource = readFileSync(path.join(root, 'src/App.jsx'), 'utf8')
const sarahSource = readFileSync(path.join(root, 'src/components/SarahAssistant.jsx'), 'utf8')

describe('M1 frontend access controls', () => {
  it('patient updates never send a nurse assignment', () => {
    const update = recordUpdatePayload(policy, 'patients', { nurse: 'Any Nurse', status: 'Observation', assigned_nurse_id: 'NUR00002' })
    assert.deepEqual(update, { table: 'patients', body: { discharge_status: 'Observation' } })
    assert.equal(recordUpdatePayload(policy, 'patients', { nurse: 'Any Nurse' }), null)
  })

  it('existing non-assignment updates keep their database mapping', () => {
    assert.deepEqual(recordUpdatePayload(policy, 'nurses', { status: 'Active' }), { table: 'nurses', body: { employment_status: 'Active' } })
    assert.deepEqual(recordUpdatePayload(policy, 'shipments', { status: 'Delayed' }), { table: 'logistics_shipments', body: { shipment_status: 'Delayed' } })
    assert.deepEqual(recordUpdatePayload(policy, 'devices', { status: 'Service dispatched', technician: 'R. Patel' }), { table: 'medical_devices', body: { operational_status: 'Service dispatched' } })
    assert.deepEqual(recordUpdatePayload(policy, 'alerts', { status: 'Resolved' }), { table: 'resilience_alerts', body: { alert_status: 'Resolved' } })
    assert.equal(recordUpdatePayload(policy, 'unknown', { status: 'x' }), null)
  })

  it('no role is granted an H6-controlled field in the shared policy', () => {
    for (const [role, tables] of Object.entries(policy.table_update)) {
      for (const [table, fields] of Object.entries(tables)) {
        const blocked = policy.h6_controlled_fields[table] || []
        assert.ok(!blocked.includes('*'), `${role} may update ${table}`)
        assert.deepEqual(fields.filter(field => blocked.includes(field)), [], `${role} on ${table}`)
      }
    }
  })

  it('scenario buttons follow the per-scenario execute policy', () => {
    assert.equal(canExecuteScenario(policy, 'Logistics Manager', 'SCN1'), true)
    assert.equal(canExecuteScenario(policy, 'Logistics Manager', 'SCN2'), false)
    assert.equal(canExecuteScenario(policy, 'Administrator', 'SCN2'), true)
    assert.equal(canExecuteScenario(policy, 'Head Nurse', 'SCN2'), false)
    assert.equal(canExecuteScenario(policy, undefined, 'SCN1'), false)
  })

  it('App.jsx has no direct nurse reassignment and sends no spoofable identity headers', () => {
    assert.doesNotMatch(appSource, /Confirm reassignment/)
    assert.doesNotMatch(appSource, /assigned_nurse_id:\s*data\.nurses/)
    assert.doesNotMatch(appSource, /X-User-Name|X-User-Role|X-Nurse-Id/)
    assert.doesNotMatch(appSource, /acknowledge\?actor=/)
    assert.match(appSource, /Open H6 for this patient/)
    assert.match(appSource, /\/api\/tables/)
  })

  it('H6 hand-off is offered only for patients the backend will match', () => {
    // Same statuses h6_agent._recommendations refuses with 409.
    for (const status of ['Discharged', 'discharged ', 'Closed', 'INACTIVE']) assert.equal(isH6EligiblePatient(status), false, status)
    for (const status of ['Admitted', 'Under Observation', 'Transferred', 'Active', '', undefined]) assert.equal(isH6EligiblePatient(status), true, String(status))
    assert.match(appSource, /isH6EligiblePatient\(selected\.record\.status\)\?<small>\{H6_INELIGIBLE_NOTICE\}<\/small>/)
  })

  it('H6 preselects a handed-off patient only for that hand-off', () => {
    assert.match(sarahSource, /initialPatientId=\{launchPatientId\}/)
    assert.doesNotMatch(sarahSource, /initialPatientId=\{launch\?\.patientId/)
    assert.match(sarahSource, /function showAgentList\(\) \{ setSelectedAgent\(''\); setLaunchPatientId\(''\) \}/)
    assert.match(sarahSource, /function closePanel\(\) \{ setOpen\(false\); showAgentList\(\) \}/)
    assert.match(sarahSource, /className="sarah-assistant-back" onClick=\{showAgentList\}/)
  })
})
