// Explain mode: what each part of the command centre is, for every screen and persona.
// The text describes the application itself; values shown in a brief are read from the element that was clicked.
import { SCREENS } from './nav'

/** What the signed-in person can see, by persona scope in shared/access-policy.json. */
export const EXPLAIN = {
  hospital: 'You see records for your hospital only.',
  own_patients: 'You see patients assigned to you, and device positions in your hospital without other patients’ names.',
  network: 'You see operational records for every hospital. Patient names are hidden.',
  nursing: 'You oversee every nurse in every hospital and the patients assigned to them, with their treatment and devices. Clinical nurses see only their own patients.',
}

/** Purpose and main actions of every screen. A test keeps this in step with nav.js. */
export const SCREEN_HELP = {
  'command-center': ['The Head Nurse home: patients in care, decisions waiting for you, serious care gaps, staffing load and equipment readiness.', 'Open a figure to see the records behind it, or act on an item under "Needs you now".'],
  coordination: ['The Patient Care Coordinator home: visits, missed therapy, care plans and decisions for your hospital.', 'Start a workflow from an item that needs you, or open the records behind a figure.'],
  'my-shift': ['Your shift as a nurse: your patients ranked by need, your visits and the decisions that involve you.', 'Open a patient, record a visit or confirm a step at the bedside.'],
  network: ['The network command view: every hospital’s devices, recalls, supply and workflows on one page.', 'Find the hospital or workflow that needs attention and open it.'],
  'asset-health': ['The biomedical home: device readiness, open alarms, recalls and service work for your hospital.', 'Open a device problem or start a device workflow.'],
  service: ['The vendor home: work orders, service commitments (SLA) and recalls for the devices you service.', 'Open a work order and record the closing evidence.'],
  supply: ['The logistics home: stock against reorder points, deliveries on the way and patients close to running out.', 'Respond to a delayed delivery or a low stock item.'],
  admin: ['System health: services, database, Gemini, integrations, stopped workflows and failed sign-ins. No patient details are shown.', 'Check that every service is connected and investigate errors.'],
  workflows: ['Task flow: every request, the agents working on it, and the decisions people made, step by step.', 'Open a workflow to follow its timeline and decide the steps waiting for your role.'],
  operations: ['Operations: live work grouped by state (running, waiting for a person, completed, stopped).', 'Open any item to see where it is.'],
  missions: ['Device missions: each device problem from detection to a verified outcome.', 'Start a device workflow or follow one to closure.'],
  visits: ['Visits & nurse match: home visits in the next 72 hours with the weather at the visit time, and nurse matching.', 'Keep, move to remote or defer a visit, and match a nurse.'],
  'care-plans': ['Care plans: each patient’s therapy plan, tier and follow-up rules.', 'Open a patient to review risk, eligibility and the next best action, and change the plan.'],
  'field-phone': ['Field nurse phone: what the visiting nurse sees on the road.', 'Record arrival, completion and notes for a visit.'],
  patients: ['Patients in your scope, highest acuity first, with their nurse and care plan.', 'Search by name, id or condition, and open a patient for sessions, risks, devices and agent reviews.'],
  workforce: ['Workforce: every nurse in your scope with load against capacity, shift, recent sessions and assigned patients.', 'Select a nurse to see their patients, and match a different nurse to a patient.'],
  handover: ['Handover: patients ranked for the next shift, open decisions, notes and the last 12 hours of workflow activity.', 'Write a note for the unit or a patient, and acknowledge notes from the previous shift.'],
  'work-orders': ['Work orders: device service from proposal to verified closure, with SLA time left.', 'Record evidence; closure is blocked until all evidence is in.'],
  shipments: ['Shipments: deliveries on the way, problems first, with alternative hubs.', 'Update a shipment status or start a weather disruption workflow.'],
  procurement: ['Procurement: stock check, two approvals (need, then order) and receipt.', 'Raise, approve, decline or receive a requisition.'],
  escalations: ['Escalations & risks: what is late, stopped or still open across hospitals.', 'Open the late decision, work order or workflow and move it on.'],
  tracker: ['Device tracker: where each device is, floor by floor, with alerts.', 'Find a device by id or type and open its record.'],
  ar: ['AR bedside: scan a device code with the camera to see its live record over the picture.', 'Scan or type a device id; report a problem from the record.'],
  'care-gaps': ['Care gap radar: patients and decisions that fall outside the care rules (missed sessions, faulty devices, nurses over capacity, late decisions).', 'Set how much each gap type may start automatically, and start the workflow that closes a gap.'],
  'device-gaps': ['Device gap radar: devices that fall outside the device rules (recalls, overdue maintenance, alarms).', 'Set the autopilot level for each gap and start the workflow that closes it.'],
  forecast: ['Forecast: equipment demand in the next 24 hours, maintenance by week and stock days left. Built from rules, not a trained model.', 'See what is due and plan ahead.'],
  whatif: ['What-if simulator: test pressure on staff, devices and supply. Live records never change.', 'Move the sliders and read the effects and the proposals.'],
  analytics: ['Analytics: sessions by week, devices by type, shipments by status, workflows and decisions.', 'Compare trends over time for your scope.'],
  scenarios: ['Scenarios: recorded end-to-end cases from the original dataset, and live versions you can run.', 'Open a scenario or run it live.'],
  gis: ['Campus & region map: devices inside the hospital, deliveries and patient homes outside it.', 'Switch between floor, campus and region, and open what is on the map.'],
  twin3d: ['3D digital twin: a model of the building with recorded device positions.', 'Rotate the model and select a device.'],
  weather: ['Weather intelligence: current conditions, the daily outlook and their effect on home visits and deliveries.', 'Choose a city or a demonstration preset and decide the affected visits.'],
  ask: ['Copilot: ask anything about the app’s records in plain words; the agents read only records you may see.', 'Type a question or pick a suggestion; answers name the agents used.'],
  swarm: ['Agent swarm: the recorded hand-offs between agents in your scope, as they happened.', 'Follow which agent passed what to which.'],
  atlas: ['Agent atlas: what each of the 24 agents does, what it reads and where it stops.', 'Open an agent and run it on a record you may see.'],
  users: ['Users & roles: accounts, scope and the permissions of each role.', 'Disable or enable an account.'],
  'agent-runs': ['Agent executions: every recorded agent run with measured time and result.', 'Find slow or failed runs.'],
  security: ['Security: current settings checks, known limits and sign-in events.', 'Review failed sign-ins and settings.'],
  compliance: ['Compliance: automated checks on live records and recent patient record access.', 'Open a failing check to see the records behind it.'],
  audit: ['Audit trail: who did what, when, on which record, including every agent run and decision.', 'Filter and export the record.'],
}

/** Header, side bar and assistants (data-explain keys). */
const SHELL = {
  ticker: ['Live agent activity', 'The last agent steps recorded in your scope, newest first. Click one to open its workflow.'],
  who: ['Your scope', 'The hospital you work for (or "All hospitals"), your name and your role.'],
  clock: ['Date and time', 'Your computer’s date and time. Times in the app are shown in your own time zone.'],
  weather: ['Weather chip', 'Current conditions at your hospital’s city from the weather service, with a go, caution or no-go level for travel. Opens Weather intelligence.'],
  decisions: ['Decisions waiting', 'How many workflow steps are waiting for your role to approve or reject. Opens Task flow.'],
  explain: ['Explain', 'Turns explain mode on and off. While it is on, clicking anything shows what it is instead of using it.'],
  bell: ['Notifications', 'Messages for your role: new decisions, rejections, alerts. The number is how many are unread.'],
  theme: ['Theme', 'Switches between the dark and the light look. The choice is remembered on this computer.'],
  account: ['Your account', 'Your name, role and when the session ends, with sign out and the classic view.'],
  brand: ['Care Compass', 'Tata Consultancy Services Healthcare GIS Command Center. The menu below lists only the screens your role may open.'],
  collapse: ['Collapse menu', 'Narrows the side menu to icons, to give the page more room.'],
  'launch-copilot': ['Copilot', 'The assistant for everything in the app: ask about decisions, devices, recalls, patients, supplies or visits in plain words.'],
  'launch-sarah': ['Sarah', 'The care coordinator. Give a patient id and Sarah engages the care agents H1 to H6 one after another, shows each one working, and then tells you the patient’s current stage with links to the record and workflow.'],
  'copilot-panel': ['Copilot conversation', 'Questions and answers. Each answer names the agents that read the records and says whether Gemini or the rules answered.'],
  'sarah-panel': ['Sarah', 'Each request shows which care agents Sarah engaged, what each found, how the patient was passed between them, and the patient’s current status.'],
}

/** Section titles used across screens. */
const CARDS = {
  'Needs you now': 'Live items that need your role, each with one action. An item already being handled opens its workflow instead of starting a second one.',
  Workflows: 'Workflows by state: waiting for a person, running, completed or stopped.',
  'Staffing load': 'Nurses with the highest load against their capacity. Red means at or over capacity.',
  'Device readiness': 'Devices that are available, in use, or not ready (fault, maintenance, recall or low battery).',
  Nurses: 'Nurses in your scope with shift, status, sessions in the last 30 days and load against capacity. Select one to see their patients.',
  Sessions: 'Therapy sessions for this patient: when, how (home visit, remote, in person) and the recorded status.',
  Risks: 'Open and closed risks recorded for this patient, with severity.',
  Devices: 'Devices linked to this patient or this view, with their readiness.',
  'Follow-up cases': 'Intervention cases opened for this patient and their status.',
  'Change the plan': 'Change the care plan tier, follow-up hours and visit mode. Saved with an audit record.',
  Visits: 'Home visits in the next 72 hours with the weather at the visit time and the decision taken.',
  'Patients first': 'Patients ranked for the next shift by acuity, open high risks and device problems.',
  'Write a note': 'A handover note for the whole unit or one patient. The next shift acknowledges it.',
  'Open decisions': 'Workflow steps waiting for a decision in your scope.',
  Notes: 'Handover notes, newest first, with who acknowledged them.',
  'Last 12 hours': 'Workflows that changed in the last 12 hours.',
  'Activity timeline': 'Each step of this workflow: which agent or person acted, what it found and how long it took.',
  Request: 'What started this workflow and its inputs.',
  Decisions: 'Approval gates in this workflow: who may decide, the options, and what was chosen.',
  'Audit record': 'Audit entries for this workflow and its decisions.',
  Outcome: 'What the approved workflow changed in the records.',
  'Autopilot levels': 'How far each gap type may go on its own: suggest only, start the workflow, or stop.',
  Evidence: 'The four closing items a work order needs before it can be closed.',
  Alerts: 'Device and geofence alerts in this view.',
  Gemini: 'Whether Gemini is configured and answering, the model in use and the last error.',
  Database: 'Database connection, migrations and table sizes.',
  Integrations: 'Weather and road routing services and whether they answer.',
  'Stopped workflows': 'Workflows that failed or were rejected.',
  'Model errors': 'Recent failed Gemini calls and why they failed.',
  'Failed sign-ins': 'Recent failed sign-in attempts.',
  'Gemini usage and cost': 'Gemini calls, tokens and the estimated cost.',
  'Demonstration records': 'Records marked DEMO, added so workflows have current dates.',
  Accounts: 'Demo accounts, their role and whether they are enabled.',
  'Role permissions': 'Screens, agents and actions each role has, from shared/access-policy.json.',
  'Current conditions': 'Weather now at the chosen city with the travel level.',
  'Daily outlook': 'The forecast by day.',
  'Home visits': 'Visits affected by the forecast.',
  'Equipment demand, next 24 hours': 'Expected requests by device type from recorded acuity, against spare devices. Placeholder rates, not a prediction.',
  'Maintenance by week': 'Devices whose maintenance falls due each week.',
  Assumptions: 'The pressures you are testing.',
  Effects: 'The effect of the assumptions on capacity, devices, visits and deliveries, before and after.',
  Proposals: 'What the agents would propose and who would approve it.',
  'Sessions by week': 'Completed and missed sessions each week.',
  Checks: 'Each automated check and whether it passed.',
  'Recent patient record access': 'Who opened which patient record, from the audit trail.',
}

/** Status words shown in badges. */
const STATUS = {
  critical: 'Highest severity or acuity: needs attention first.', high: 'High severity or acuity.', moderate: 'Moderate severity or acuity.', low: 'Low severity or acuity.',
  'awaiting approval': 'The workflow is paused until the named role approves or rejects a step.', running: 'Agents are working on it now.', completed: 'Finished; the approved changes were written.',
  failed: 'Stopped by an error or a rule; nothing further was changed.', rejected: 'A person rejected a step, with a reason; nothing was changed.', missed: 'The session did not take place.',
  scheduled: 'Booked for a future time.', operational: 'Working normally.', maintenance: 'Out of use for maintenance.', available: 'Ready for use and not assigned.', 'in use': 'Assigned to a patient.',
  open: 'Not yet assigned or resolved.', assigned: 'Someone is responsible for it.', closed: 'Resolved and closed.', go: 'Safe to travel.', caution: 'Travel with care; check before leaving.', 'no-go': 'Do not travel; reschedule or go remote.',
  delayed: 'Behind its expected time.', 'in transit': 'On the way.', delivered: 'Received at the destination.', active: 'Current and in force.', 'on leave': 'Not working at present.',
  breached: 'Past its service commitment (SLA).', 'at risk': 'Close to its service commitment (SLA).', 'on track': 'Within its service commitment (SLA).', pending: 'Waiting for a decision.', approved: 'Approved by the named role.',
  done: 'The agent ran and Gemini reasoned over its results.', 'done, rules only': 'The agent ran by its rules; Gemini did not add reasoning (not configured, not needed, or unavailable).',
  'not for your role': 'Your role does not use this agent, so Sarah did not run it.', refused: 'The record is outside your scope, so the agent did not read it.', 'needs information': 'The agent needs more input, such as a patient id.',
  'checking records': 'The agent is reading the records now.', 'gemini reasoning': 'The rules have finished; Gemini is reasoning over what they found.', queued: 'Waiting its turn.',
  'under observation': 'Recorded as under observation.', admitted: 'Recorded as admitted.', transferred: 'Recorded as transferred to another site.', discharged: 'Recorded as discharged.',
}

/** Terms explained when they appear in what was clicked. */
const TERMS = [
  [/acuity/i, 'Acuity', 'How much care the patient needs, as recorded: Critical, High, Moderate or Low.'],
  [/adheren/i, 'Adherence', 'Completed sessions out of the sessions that have fallen due.'],
  [/\bSLA\b|service commitment/i, 'SLA', 'The time by which service must be restored; work orders show the time left.'],
  [/approv|decide|decision|gate/i, 'Approval', 'Agents only recommend. A named role approves every change to a device, visit, nurse, plan or shipment, and the decision is audited.'],
  [/workflow/i, 'Workflow', 'A sequence of agent steps and human decisions that handles one event, such as a missed session or a faulty device.'],
  [/care gap|\bgaps?\b/i, 'Care gap', 'A record that falls outside the care or device rules, such as a missed session or a nurse over capacity.'],
  [/recall/i, 'Recall', 'A manufacturer notice for a device; affected devices are checked and quarantined.'],
  [/quarantin/i, 'Quarantine', 'A locked area where a recalled or faulty device is kept out of use.'],
  [/geofence/i, 'Geofence', 'An allowed area for a device; leaving it raises an alert.'],
  [/reorder/i, 'Reorder point', 'The stock level at which an item should be ordered again.'],
  [/capacity|load|utilis/i, 'Load and capacity', 'Patients assigned to a nurse against the number they may take.'],
  [/evidence/i, 'Evidence', 'The records an agent read (E1, E2 …) or the items a work order needs before closing.'],
  [/handover/i, 'Handover', 'Information passed from one shift to the next.'],
  [/synthetic|DEMO/, 'Synthetic data', 'All patient records are synthetic. Records marked DEMO were added so workflows have current dates.'],
  [/autopilot/i, 'Autopilot level', 'How far a gap type may proceed on its own; a person still approves every change.'],
  [/gemini/i, 'Gemini', 'Google’s model. Agents ask it to reason over their own results; when it is not available the rules answer and say so.'],
  [/rules only|rule-based|rules\b/i, 'Rules', 'Deterministic checks written in the app. They always run first, with or without Gemini.'],
  [/audit/i, 'Audit trail', 'An append-only record of every view, agent run and decision.'],
  [/telemetry|health score/i, 'Device health', 'A score from the device’s telemetry and alarms.'],
  [/work order|ticket/i, 'Work order', 'A service job on a device, with an SLA and closing evidence.'],
  [/requisition/i, 'Requisition', 'A request for stock that needs two approvals before it is ordered.'],
  [/\bhubs?\b|distribution/i, 'Hub', 'A distribution centre that ships supplies to hospitals.'],
  [/care plan|episode|tier/i, 'Care plan', 'The patient’s therapy episode: type, tier, follow-up rules and planned end.'],
  [/twin/i, 'Digital twin', 'A model of the building with recorded device positions.'],
  [/forecast/i, 'Forecast', 'Rule-based projections from current records, not a trained model.'],
  [/what-if|simulat/i, 'What-if', 'A calculation on live records that never changes them.'],
]

/** Buttons: what pressing them does. First match wins. */
const ACTIONS = [
  [/review risk/i, 'Runs H1 Patient Risk Assessment on this patient. It reads the recorded risk signals; it never diagnoses.'],
  [/next best action/i, 'Runs H5 Care Action Coordinator, which combines H1 to H4 and proposes the next action. A proposal is not an approval.'],
  [/check eligibility/i, 'Runs H4 Care Eligibility Checker: whether a care action fits the patient’s status and plan.'],
  [/match a nurse|nurse match/i, 'Runs H6 Nurse Matching: eligible nurses by specialty, availability and capacity. Only the Head Nurse approves a change of nurse.'],
  [/^start|request equipment|report/i, 'Starts a workflow. Agents prepare the evidence and a proposal; nothing changes until the named role approves.'],
  [/approve/i, 'Approves this step. The workflow continues and writes the approved change, with an audit record.'],
  [/reject|decline/i, 'Rejects this step. A reason is required, and nothing is changed.'],
  [/decide|respond|review/i, 'Opens the item so you can decide or act on it.'],
  [/acknowledge/i, 'Marks the note as read by you, so the previous shift knows it was received.'],
  [/add note/i, 'Saves the handover note with your name.'],
  [/mark all read/i, 'Marks every notification as read.'],
  [/export|download|csv/i, 'Downloads the records shown as a file.'],
  [/try again|refresh|reload/i, 'Loads the data again from the server.'],
  [/show more/i, 'Shows more rows of this table.'],
  [/sign out/i, 'Ends your session on this computer.'],
  [/classic/i, 'Opens the original Care Compass screens.'],
  [/^ask$|send/i, 'Sends your question to the assistant.'],
  [/run/i, 'Runs the agent on the record you chose and shows its evidence and reasoning.'],
  [/open|view|go to|^go\b/i, 'Opens the screen or record named on the button.'],
  [/close|cancel|dismiss/i, 'Closes this without changing anything.'],
]

const text = el => (el?.innerText || el?.getAttribute?.('aria-label') || el?.textContent || '').replace(/\s+/g, ' ').trim()
const clip = (s, n = 160) => s.length > n ? `${s.slice(0, n - 1)}…` : s
const cardTitle = el => text(el?.closest('.card, .modal, .assist-panel')?.querySelector('h2, header b'))

function terms(s, agents) {
  const found = TERMS.filter(([re]) => re.test(s)).slice(0, 3).map(([, t, d]) => ({ term: t, text: d }))
  const codes = [...new Set(s.match(/\b[CHMS][1-6]\b/g) || [])].slice(0, 3)
  return [...codes.filter(c => agents[c]).map(c => ({ term: `${c} ${agents[c].name}`, text: agents[c].responsibility })), ...found]
}

/**
 * Brief for the element that was clicked: { el, kind, title, lines, terms, page, scope }.
 * ctx: { me, screen, agents: { [id]: { name, responsibility } } }
 */
export function describe(target, ctx) {
  const { me, screen, agents = {} } = ctx
  const at = sel => target.closest(sel)
  const page = SCREEN_HELP[screen] ? `${SCREENS[screen][0]}: ${SCREEN_HELP[screen][0]}` : null
  const out = (el, kind, title, lines, extra = '') => ({ el, kind, title: clip(title || kind, 90), lines: lines.filter(Boolean), terms: terms(`${title} ${lines.join(' ')} ${extra}`, agents), page, scope: EXPLAIN[me.scope] })
  let el
  if ((el = at('[data-explain]'))) {
    const [t, d] = SHELL[el.dataset.explain] || [text(el), '']
    return out(el, 'Part of the app', t, [d])
  }
  if ((el = at('[data-screen]'))) {
    const id = el.dataset.screen, [purpose, can] = SCREEN_HELP[id] || []
    return { ...out(el, 'Menu item', SCREENS[id]?.[0] || id, [purpose, can && `What you can do: ${can}`]), page: null }
  }
  if ((el = at('.badge'))) {
    const v = text(el), d = STATUS[v.toLowerCase()] || STATUS[v.toLowerCase().replace(/_/g, ' ')]
    return out(el, 'Status', v, [d || `A label on "${cardTitle(el) || 'this item'}". Its colour shows urgency: red needs action, amber is waiting or at risk, blue is in progress, green is fine.`])
  }
  if ((el = at('.kpi'))) {
    const label = text(el.querySelector('strong')), value = text(el.querySelector('b')), note = text(el.querySelector('small'))
    return out(el, 'Indicator', label, [`${value}${note ? ` (${note})` : ''}, counted from live records in your scope.`, el.tagName === 'BUTTON' && 'Click it (with explain mode off) to open the screen that lists the records behind it.'])
  }
  if ((el = at('th'))) return out(el, 'Column', text(el), [`A column of "${cardTitle(el) || 'this table'}".`], cardTitle(el))
  if ((el = at('.sstep'))) {
    const s = text(el.querySelector('summary'))
    return out(el, 'Care agent step', s, ['One care agent that Sarah engaged. The badge shows where it is: checking records, Gemini reasoning, done, or why it did not run. Open it for findings, evidence and reasoning.'])
  }
  if ((el = at('.pstatus'))) return out(el, 'Patient status', text(el.querySelector('h3')) || 'Current status', ['Where the patient is now in the care journey (in care, care plan, therapy, recovery and follow-up, discharged), built by rules from the patient’s records and what the agents found. The links open the patient record and the workflows.'])
  if ((el = at('.btn, button, a[href]'))) {
    const t = text(el) || el.getAttribute('title') || 'Button', d = ACTIONS.find(([re]) => re.test(t))?.[1]
    return out(el, 'Action', t, [d || `An action on "${cardTitle(el) || 'this page'}".`, 'It runs only if your role allows it; the server checks again.'])
  }
  if ((el = at('tr'))) {
    const heads = [...(el.closest('table')?.querySelectorAll('th') || [])].map(text).filter(Boolean)
    return out(el, 'Record', clip(text(el.cells?.[0]) || 'Row'), [`One record in "${cardTitle(el) || 'this table'}"${heads.length ? `, with ${heads.join(', ').toLowerCase()}` : ''}.`, el.classList.contains('click') && 'Click it (with explain mode off) to open the record.'], text(el))
  }
  if ((el = at('.needs li'))) return out(el, 'Needs you now', text(el.querySelector('b')), [text(el.querySelector('span')), CARDS['Needs you now']])
  if ((el = at('.donut, .bars, .ring'))) return out(el, 'Chart', cardTitle(el) || 'Chart', [CARDS[cardTitle(el)] || 'A chart from live records in your scope.', clip(el.getAttribute('aria-label') || text(el), 220)])
  if ((el = at('.card, .modal'))) {
    const t = cardTitle(el), sub = text(el.querySelector('.card-h p, header p'))
    return out(el, 'Section', t || 'Section', [CARDS[t] || (sub ? `${sub}.` : 'A section of this page.'), sub && CARDS[t] ? sub : null], text(el).slice(0, 300))
  }
  if ((el = at('.assist-panel'))) return out(el, 'Assistant', SHELL[`${el.id.replace('-panel', '')}-panel`]?.[0], [SHELL[`${el.id.replace('-panel', '')}-panel`]?.[1]])
  el = at('.page-h') || at('main') || target
  const [purpose, can] = SCREEN_HELP[screen] || []
  return { ...out(el, 'This page', SCREENS[screen]?.[0], [purpose, can && `What you can do: ${can}`]), page: null }
}
