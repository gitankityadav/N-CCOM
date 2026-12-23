import { useEffect, useMemo, useState } from 'react'
import { Activity, AlertTriangle, CheckCircle2, Clock3, RefreshCw, ShieldCheck, TrendingUp, BrainCircuit } from 'lucide-react'

const titleFor = value => value.replaceAll('_', ' ').replace(/\b\w/g, c => c.toUpperCase())
const preferred = ['patient_id','nurse_id','hospital_id','severity','acuity_level','risk_score','status','session_status','scheduled_datetime_utc','primary_condition','first_name','last_name','title','description','name']
const closed = new Set(['resolved','closed','inactive','cleared','complete','completed','cancelled','canceled','discharged'])
const displayValue = value => value !== null && typeof value === 'object' ? JSON.stringify(value) : String(value)

async function readAgentResponse(response) {
  if (!(response.headers.get('content-type') || '').includes('application/json')) {
    await response.text()
    throw new Error(`Sarah agent service returned a non-JSON response (HTTP ${response.status}).`)
  }
  try { return await response.json() }
  catch { throw new Error(`Sarah agent service returned invalid JSON (HTTP ${response.status}).`) }
}

function responseError(payload, fallback) {
  const detail = payload?.detail
  if (typeof detail === 'string') return detail
  if (detail && typeof detail === 'object') return detail.error || detail.message || detail.reason || JSON.stringify(detail)
  return payload?.error || payload?.message || fallback
}

function recordTitle(row, index) {
  const name = [row.first_name, row.last_name].filter(Boolean).join(' ')
  return name || row.patient_id || row.nurse_id || row.alert_id || row.session_id || row.device_id || row.risk_id || row.title || row.name || `Record ${index + 1}`
}

function RecordList({ records }) {
  if (!records?.length) return <p className="empty">No matching records were returned by PostgreSQL.</p>
  return <div className="sarah-agent-records">{records.map((row, index) => {
    const level = String(row.severity || row.acuity_level || '').toLowerCase()
    const priority = level === 'critical' ? 'critical' : level === 'high' ? 'high' : level === 'moderate' || level === 'medium' ? 'medium' : 'low'
    return <article className="sarah-agent-record" key={row.patient_id || row.nurse_id || row.alert_id || row.session_id || row.device_id || row.risk_id || index}>
      <div className="sarah-agent-record-heading"><b>{recordTitle(row, index)}</b>{(row.severity || row.acuity_level) && <span className={`sarah-priority ${priority}`}>{String(row.severity || row.acuity_level).toUpperCase()}</span>}</div>
      <div>{preferred.filter(key => row[key] !== undefined && row[key] !== null && String(row[key]).trim() !== '' && !['first_name','last_name'].includes(key)).slice(0, 7).map(key =>
        <span key={key}><strong>{titleFor(key)}:</strong> {displayValue(row[key])}</span>)}</div>
    </article>
  })}
  </div>
}

function analyse(agentCode, payload) {
  const sections = payload?.sections || [{ name: 'Live records', records: payload?.records || [] }]
  const records = sections.flatMap(section => section.records || [])
  const patients = records.filter(row => row.patient_id)
  const critical = records.filter(row => ['critical'].includes(String(row.severity || row.acuity_level || '').toLowerCase())).length
  const high = records.filter(row => ['high'].includes(String(row.severity || row.acuity_level || '').toLowerCase())).length
  const now = Date.now()
  const overdue = records.filter(row => {
    const date = row.scheduled_datetime_utc ? new Date(row.scheduled_datetime_utc).getTime() : NaN
    const status = String(row.session_status || row.status || '').toLowerCase()
    return Number.isFinite(date) && date < now && !closed.has(status)
  }).length
  const open = records.filter(row => !closed.has(String(row.status || row.session_status || '').toLowerCase())).length
  const avgRiskValues = patients.map(row => Number(row.risk_score)).filter(Number.isFinite)
  const avgRisk = avgRiskValues.length ? avgRiskValues.reduce((a,b)=>a+b,0)/avgRiskValues.length : null
  const metrics = []
  const findings = []
  if (agentCode === 'PATIENT_CARE') {
    metrics.push({label:'Patients evaluated',value:patients.length,tone:'sage'}, {label:'Critical acuity',value:critical,tone:'critical'}, {label:'High acuity',value:high,tone:'high'}, {label:'Mean recorded risk',value:avgRisk === null ? '—' : avgRisk.toFixed(1),tone:'info'})
    if (critical) findings.push({tone:'critical',title:`${critical} critical-acuity patient record(s)`,detail:'These records carry a Critical acuity label and should be reviewed by the responsible clinical team.'})
    if (high) findings.push({tone:'high',title:`${high} high-acuity patient record(s)`,detail:'High-acuity records are separated for priority review using the recorded acuity field.'})
    if (!critical && !high) findings.push({tone:'sage',title:'No Critical or High acuity labels in the returned set',detail:'This is limited to the records returned in this analysis; it is not a clinical clearance.'})
  } else if (agentCode === 'CLINICAL_ALERT') {
    const riskSection = sections.find(s => /risk/i.test(s.name))?.records || []
    const alarmSection = sections.find(s => /alarm/i.test(s.name))?.records || []
    metrics.push({label:'Open risk entries',value:riskSection.length,tone:'info'}, {label:'Device alarms',value:alarmSection.length,tone:'high'}, {label:'Critical severity',value:critical,tone:'critical'}, {label:'High severity',value:high,tone:'high'})
    if (critical) findings.push({tone:'critical',title:`${critical} critical-severity item(s)`,detail:'Prioritise immediate review by the designated clinical or device-response owner.'})
    if (alarmSection.length) findings.push({tone:'high',title:`${alarmSection.length} device alarm record(s)`,detail:'Review alarm status and confirm the linked device and patient context before escalation.'})
    if (!riskSection.length && !alarmSection.length) findings.push({tone:'sage',title:'No open alert records returned',detail:'No unresolved risk-register entries or device alarms were present in this returned set.'})
  } else if (agentCode === 'CARE_PLANNING') {
    metrics.push({label:'Activities evaluated',value:records.length,tone:'info'}, {label:'Overdue activities',value:overdue,tone:overdue?'critical':'sage'}, {label:'Open activities',value:open,tone:'high'}, {label:'Completed / closed',value:Math.max(0,records.length-open),tone:'sage'})
    findings.push(overdue ? {tone:'critical',title:`${overdue} overdue activity record(s)`,detail:'Scheduled time is earlier than now and the recorded status is not completed or cancelled.'} : {tone:'sage',title:'No overdue activities detected in returned records',detail:'The check compared scheduled_datetime_utc with the current time and excluded completed or cancelled sessions.'})
  } else if (agentCode === 'HANDOVER') {
    const sessionCount = (sections.find(s=>/therapy/i.test(s.name))?.records || []).length
    const alarmCount = (sections.find(s=>/alarm/i.test(s.name))?.records || []).length
    metrics.push({label:'Active patients',value:patients.length,tone:'info'}, {label:'Pending sessions',value:sessionCount,tone:'high'}, {label:'Open device alarms',value:alarmCount,tone:alarmCount?'critical':'sage'}, {label:'Critical / high acuity',value:critical+high,tone:critical?'critical':'high'})
    if (critical+high) findings.push({tone:critical?'critical':'high',title:`${critical+high} high-priority patient record(s)`,detail:'Carry these recorded acuity labels into the shift discussion and confirm the latest clinical notes.'})
    if (sessionCount || alarmCount) findings.push({tone:alarmCount?'critical':'high',title:'Unresolved work to carry forward',detail:`${sessionCount} pending session record(s) and ${alarmCount} open alarm record(s) are included in this handover preparation view.`})
    if (!findings.length) findings.push({tone:'sage',title:'No outstanding items identified in returned records',detail:'The receiving shift must still validate the source systems and acknowledge handover.'})
  } else {
    const summary = payload.summary || {}
    Object.entries(summary).forEach(([key,value])=>metrics.push({label:titleFor(key),value:Number(value).toLocaleString(),tone:/alarm|risk|ticket|work_order/i.test(key)?'high':'info'}))
    findings.push({tone:'info',title:'Operational snapshot calculated',detail:'Counts are read from the existing operational tables. Use the source modules to investigate bottlenecks; these totals are not forecasts.'})
  }
  return {metrics,findings,sections,recordCount:records.length,critical,high,overdue}
}

export default function SarahAgentWorkspace({ agent, apiBase, apiFetch }) {
  const [payload, setPayload] = useState(null)
  const [busy, setBusy] = useState(true)
  const [error, setError] = useState('')
  const [lastRun, setLastRun] = useState(null)

  async function load() {
    setBusy(true); setError('')
    try {
      const response = await apiFetch(`${apiBase}/api/sarah/agents/${encodeURIComponent(agent.code)}`)
      const body = await readAgentResponse(response)
      if (!response.ok) throw new Error(responseError(body, 'Unable to load this agent workspace.'))
      setPayload(body); setLastRun(new Date())
    } catch (e) { setError(e.message || 'Unable to load agent data.') }
    finally { setBusy(false) }
  }
  useEffect(() => { load() }, [agent.code])

  const analysis = useMemo(() => payload ? analyse(agent.code, payload) : null, [payload, agent.code])
  return <section className="sarah-agent-workspace">
    <div className="sarah-agent-toolbar"><div><span className="sarah-agent-live"><Activity size={13}/> LIVE POSTGRESQL ANALYSIS</span><p>Rule-based checks · Evidence from current database records</p></div>
      <button className="secondary" onClick={load} disabled={busy}><RefreshCw size={14} className={busy?'spin':''}/> {busy?'Analysing':'Recalculate'}</button></div>
    {busy && <div className="sarah-analysis-progress"><span/><b>Evaluating records, checking status and calculating priorities…</b></div>}
    {error && <p className="h6-error" role="alert">{error}</p>}
    {analysis && <>
      <div className="sarah-analysis-heading"><div><span className="sarah-analysis-kicker"><BrainCircuit size={14}/> ANALYSIS RESULT</span><h3>What the agent found</h3><p>{analysis.recordCount.toLocaleString()} returned records evaluated · {lastRun ? `Calculated ${lastRun.toLocaleTimeString()}` : 'Calculation complete'}</p></div><span className="sarah-analysis-check"><CheckCircle2 size={15}/> Calculation complete</span></div>
      <div className="sarah-agent-metrics">{analysis.metrics.map((metric,index)=><div className={`metric-${metric.tone}`} key={metric.label}><small>{metric.label}</small><b>{metric.value}</b><i style={{'--metric-delay':`${index*70}ms`}}/></div>)}</div>
      <section className="sarah-findings"><h3><TrendingUp size={16}/> Findings and priority review</h3>
        {analysis.findings.map((finding,index)=><article className={`sarah-finding ${finding.tone}`} key={index}><span className="sarah-finding-icon">{finding.tone==='critical'||finding.tone==='high'?<AlertTriangle size={16}/>:<CheckCircle2 size={16}/>}</span><div><b>{finding.title}</b><p>{finding.detail}</p></div><span className="sarah-priority">{finding.tone.toUpperCase()}</span></article>)}
      </section>
      {analysis.sections.map(section=><section className="sarah-agent-section" key={section.name}><h3>{section.name} <small>{section.records?.length || 0} shown</small></h3><RecordList records={section.records}/></section>)}
      <p className="sarah-agent-notice"><ShieldCheck size={15}/>{payload.notice} Analysis is limited to the records returned by this endpoint; clinical decisions require authorised human review.</p>
    </>}
    {!busy && !payload && !error && <p className="empty">No analysis data available.</p>}
  </section>
}
