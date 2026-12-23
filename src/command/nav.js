import {
  Activity, AlarmClock, BarChart3, BedDouble, Bot, Boxes, Building2, CalendarClock, ClipboardCheck, ClipboardList, CloudSun, Compass, Cpu, FileClock, FlaskConical, Gauge, HeartPulse, House, Layers3, ListChecks, LocateFixed,
  Map, MessageSquareText, Network, Radar, Rocket, ScanLine, ScrollText, ServerCog, ShieldCheck, ShoppingCart, Smartphone, SlidersHorizontal, Truck, Users, UserCog, Wrench,
} from 'lucide-react'

/** Every screen id used in shared/access-policy.json. A test keeps the two in step. */
export const SCREENS = {
  'command-center': ['Command centre', House, 'Overview'], coordination: ['Coordination desk', House, 'Overview'], 'my-shift': ['My shift', House, 'Overview'], network: ['Network command', House, 'Overview'],
  'asset-health': ['Asset health', House, 'Overview'], service: ['Service & lifecycle', House, 'Overview'], supply: ['Supply & stock', House, 'Overview'], admin: ['System health', ServerCog, 'Overview'],
  workflows: ['Task flow', ListChecks, 'Work'], operations: ['Operations', Activity, 'Work'], missions: ['Device missions', Rocket, 'Work'], visits: ['Visits & nurse match', CalendarClock, 'Work'], 'care-plans': ['Care plans', HeartPulse, 'Work'],
  'field-phone': ['Field nurse phone', Smartphone, 'Work'], patients: ['Patients', BedDouble, 'Work'], workforce: ['Workforce', Users, 'Work'], handover: ['Handover', ClipboardList, 'Work'], 'work-orders': ['Work orders', Wrench, 'Work'],
  shipments: ['Shipments', Truck, 'Work'], procurement: ['Procurement', ShoppingCart, 'Work'], escalations: ['Escalations & risks', AlarmClock, 'Work'], tracker: ['Device tracker', LocateFixed, 'Work'], ar: ['AR bedside', ScanLine, 'Work'],
  'care-gaps': ['Care gap radar', Radar, 'Insight'], 'device-gaps': ['Device gap radar', Radar, 'Insight'], forecast: ['Forecast', Gauge, 'Insight'], whatif: ['What-if simulator', SlidersHorizontal, 'Insight'], analytics: ['Analytics', BarChart3, 'Insight'],
  scenarios: ['Scenarios', FlaskConical, 'Insight'], gis: ['Campus & region map', Map, 'Insight'], twin3d: ['3D digital twin', Layers3, 'Insight'], weather: ['Weather intelligence', CloudSun, 'Insight'],
  ask: ['Ask Care Compass', MessageSquareText, 'Agents'], swarm: ['Agent swarm', Network, 'Agents'], atlas: ['Agent atlas', Bot, 'Agents'],
  users: ['Users & roles', UserCog, 'Governance'], 'agent-runs': ['Agent executions', Cpu, 'Governance'], security: ['Security', ShieldCheck, 'Governance'], compliance: ['Compliance', ClipboardCheck, 'Governance'], audit: ['Audit trail', ScrollText, 'Governance'],
}
export const GROUPS = ['Overview', 'Work', 'Insight', 'Agents', 'Governance']
export { Boxes, Building2, Compass, FileClock }

/** Keep only screens the signed-in role may open, in menu order. */
export const menuFor = screens => GROUPS.map(g => [g, Object.keys(SCREENS).filter(id => SCREENS[id][2] === g && screens.includes(id))]).filter(([, x]) => x.length)
export function parseHash(hash) {
  const [screen, q = ''] = hash.replace(/^#\/?/, '').split('?')
  return { screen, params: Object.fromEntries(new URLSearchParams(q)) }
}
export const toHash = (screen, params) => { const q = new URLSearchParams(params || {}).toString(); return `#/${screen}${q ? `?${q}` : ''}` }
