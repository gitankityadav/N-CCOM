import '@fontsource/space-grotesk/500.css'
import '@fontsource/space-grotesk/700.css'
import {useEffect,useMemo,useRef,useState} from 'react'
import {QRCodeSVG} from 'qrcode.react'
import {Activity,Users,Truck,CalendarDays,HeartPulse,ShieldCheck,Bell,Search,X,MapPin,ArrowUpRight,AlertTriangle,Clock,Plus,Download,LogOut,Stethoscope,Wrench,Brain,CheckCircle2,ChevronRight,Command,Building2,Syringe,Cpu,ShieldAlert,CloudLightning,Cloud,CloudSun,CloudDrizzle,CloudFog,CloudRain,CloudSnow,Wind,Eye,Droplets,Thermometer,Route,PackageX,ArrowLeftRight,UserRound,Mic,RefreshCw,ClipboardCheck} from 'lucide-react'
import NetworkMap from './components/NetworkMap'
import WeatherJourneyMap from './components/WeatherJourneyMap'
import Background from './components/Background'
import CountUp from './components/CountUp'
import EcgLine from './components/EcgLine'
import Login from './components/Login'
import SarahAssistant from './components/SarahAssistant'
import NursingCopilot from './components/NursingCopilot'
import PatientAnatomy from './components/PatientAnatomy'
import PatientClinicalReport from './components/PatientClinicalReport'
import DisplayModeToggle from './components/DisplayModeToggle'
import workbook from './data/workbook-sample.json'
import accessPolicy from '../shared/access-policy.json'
import {H6_ASSIGNMENT_NOTICE,H6_INELIGIBLE_NOTICE,canExecuteScenario,isH6EligiblePatient,recordUpdatePayload} from './utils/accessPolicy'
import './styles/app.css'
import './styles/daylight-theme.css'
import BrandLogo from './components/BrandLogo'

const modules=[['headnurse','Head Nurse Command',Users],['twin','Leadership Dashboard',Activity],['patients','Patient Command Center',Users],['staff','Nurse Mobility',Stethoscope],['leave','Leave & Coverage',CalendarDays],['logistics','Logistics Tower',Truck],['automation','Automation Center',RefreshCw],['ops','Service Ops',Wrench],['resilience','Resilience Center',ShieldCheck]]
const shortLabel={twin:'Twin',patients:'Patients',staff:'Nurse Mobility',leave:'Leave',logistics:'Logistics',automation:'Automation',ops:'Ops',resilience:'Resilience',trigger:'IoT Device'}
const hospitalById=Object.fromEntries(workbook.hospitals.map(h=>[h.hospital_id,h]))
const nurseById=Object.fromEntries(workbook.nurses.map(n=>[n.nurse_id,n]))

const initial={
  hospitals:workbook.hospitals,
  patients:workbook.patients.map(p=>({id:p.patient_id,name:[p.first_name,p.last_name].filter(Boolean).join(' '),age:p.age,facility:hospitalById[p.hospital_id]?.hospital_name||p.hospital_id,risk:p.acuity_level||'Moderate',care:p.encounter_type||p.primary_condition||'Care pathway',nurse:nurseById[p.assigned_nurse_id]?.full_name||p.assigned_nurse_id||'Unassigned',status:p.discharge_status||'Active',detail:p.primary_condition||'Synthetic patient record',source:p})),
  shipments:workbook.logistics_shipments.map(s=>({id:s.shipment_id,origin:[s.origin_city,s.origin_state].filter(Boolean).join(', '),destination:[s.destination_city,s.destination_state].filter(Boolean).join(', '),item:s.supply_category||s.item_description,description:s.item_description,priority:s.priority,tracking:s.tracking_number,quantity:s.quantity,status:s.shipment_status||'Unknown',eta:s.estimated_delivery_utc||'Not available',risk:s.priority||'Moderate',source:s})),
  devices:workbook.medical_devices.map(d=>({id:d.device_id,name:[d.manufacturer,d.model,d.device_type].filter(Boolean).join(' '),facility:hospitalById[d.hospital_id]?.hospital_name||d.hospital_id,unit:d.location_unit,health:d.health_score,status:d.operational_status,ticket:'See service tickets',technician:'Unassigned',source:d})),
  nurses:workbook.nurses.map(n=>({id:n.nurse_id,name:n.full_name,facility:hospitalById[n.hospital_id]?.hospital_name||n.hospital_id,specialty:n.specialty,load:n.current_patient_load,capacity:n.patient_assignment_capacity,status:n.employment_status,source:n})),
  alerts:workbook.resilience_alerts.map(a=>({id:a.alert_id,title:a.title,facility:hospitalById[a.hospital_id]?.hospital_name||a.affected_city||a.hospital_id,severity:a.severity||'Moderate',status:a.alert_status||'Active',type:a.alert_type,source:a})),
  audit:workbook.audit_log?.map(a=>({id:a.audit_id,action:a.action,entity:a.entity_type+' '+a.entity_id,actor:a.performed_by,at:a.event_datetime_utc}))||[],
  operations:{
    therapyEpisodes:workbook.therapy_episodes||[], therapySessions:workbook.therapy_sessions||[],
    nurseAssignments:workbook.nurse_patient_assignment||[], deviceAssignments:workbook.device_patient_assignment||[],
    supplyPlans:workbook.patient_supply_plan||[], shipmentAllocations:workbook.shipment_patient_allocation||[],
    shipmentEvents:workbook.shipment_events||[], inventory:workbook.inventory||[],
    distributionCenters:workbook.distribution_centers||[], suppliers:workbook.suppliers||[],
    alarms:workbook.device_alarms||[], serviceTickets:workbook.service_tickets||[],
    workOrders:workbook.work_orders||[], interventions:workbook.intervention_cases||[],
    recalls:workbook.recall_cases||[], firmwareCampaigns:workbook.firmware_campaigns||[],
    firmwareExecution:workbook.firmware_execution||[], ticketHistory:workbook.ticket_status_history||[],
    riskRegister:workbook.risk_register||[]
  },
  meta:{source:'Care Compass Synthetic Data.xlsx',asOf:new Date().toISOString(),preview:true,previewRows:100,sheetCount:32,sheets:Object.keys(workbook)}
}

const roles=['Administrator','Doctor','Nurse','Logistics Manager','Technician','Auditor','Clinical Dispatcher']
const access={'Head Nurse':['headnurse','patients','staff','leave'],Administrator:['twin','patients','logistics','automation','ops','staff','resilience'],Doctor:['twin','patients','resilience'],Nurse:['patients','leave','automation'],'Logistics Manager':['logistics','twin','resilience','automation'],Technician:['ops','resilience'],Auditor:['twin','patients','logistics','automation','ops','staff','resilience'],'IoT Device Operator':['patients'],'Clinical Dispatcher':['logistics','patients','automation','resilience']}
// Roles without an entry get no modules (deny by default); the backend policy stays authoritative.
const allowedTabs=role=>access[role]||[]
const descriptions={automation:'See automatic checks, issues that need attention and the next recommended step.',patients:'Review patient risk, care pathways, assignments and intervention status.',logistics:'Monitor supply movements, destination facilities and shipment exceptions.',ops:'Track medical device condition, maintenance and biomedical service dispatch.',staff:'See each patient’s complete nursing team, shared assignments and workload.',leave:'Plan nurse leave, nominate cover and track colleague approval.',resilience:'Manage operational threats, facility disruptions and response status.',trigger:'Simulate a bedside IoT device event and send an instant alert to the assigned nurse.'}
const scenarios=[
  ['Storm disruption logistics response','3 critical shipments halted · Regional supply continuity','HIGH PRI','logistics',CloudLightning,'rose'],
  ['Missed or delayed patient therapy','Identify affected patients and nearest available nurse','CLINICAL','patients',Syringe,'cyan'],
  ['Medical device abnormal telemetry','Review device condition and dispatch biomedical support','URGENT','ops',Activity,'amber'],
  ['Medical device recall notice','Identify devices and patients requiring audit','AUDIT','ops',PackageX,'violet'],
  ['Firmware security rollout','Review devices pending maintenance cycle','INFRA','ops',Cpu,'teal'],
  ['Multi-facility transfer audit','Review cross-facility movement and compliance','AUDIT','resilience',ArrowLeftRight,'violet']
]
const initials=name=>name.split(' ').map(x=>x[0]).join('').slice(0,2)
const tagTone=v=>/critical|delay|fail|fault/i.test(v)?'red':/high|moderate|warn|monitor|maint/i.test(v)?'amber':'green'
const weatherIcon=code=>code==null||!Number.isFinite(Number(code))?Cloud:Number(code)===0?CloudSun:Number(code)<=3?Cloud:Number(code)===45||Number(code)===48?CloudFog:Number(code)>=51&&Number(code)<=57?CloudDrizzle:Number(code)>=61&&Number(code)<=67||Number(code)>=80&&Number(code)<=82?CloudRain:Number(code)>=71&&Number(code)<=77||Number(code)===85||Number(code)===86?CloudSnow:Number(code)>=95?CloudLightning:Cloud
const weatherLabel=code=>code==null||!Number.isFinite(Number(code))?'Conditions unavailable':Number(code)===0?'Clear sky':Number(code)<=3?'Partly cloudy':Number(code)===45||Number(code)===48?'Fog':Number(code)>=51&&Number(code)<=57?'Drizzle':Number(code)>=61&&Number(code)<=67?'Rain':Number(code)>=71&&Number(code)<=77||Number(code)===85||Number(code)===86?'Snow':Number(code)>=80&&Number(code)<=82?'Rain showers':Number(code)>=95?'Thunderstorm':'Forecast conditions'
const validCoordinates=(lat,lon)=>Number.isFinite(lat)&&Number.isFinite(lon)&&lat>=-90&&lat<=90&&lon>=-180&&lon<=180&&(lat!==0||lon!==0)
const weatherDate=value=>{const text=String(value||'');return new Date(/(?:Z|[+-]\d{2}:?\d{2})$/i.test(text)?text:`${text}Z`)}
const weatherTimeLabel=value=>{const date=weatherDate(value);return Number.isNaN(date.valueOf())?'Time unavailable':`${new Intl.DateTimeFormat(undefined,{dateStyle:'medium',timeStyle:'short',timeZone:'UTC'}).format(date)} UTC`}

function JourneyWeatherIcon({code,size=22}){const Icon=weatherIcon(Number(code));return <Icon size={size} aria-hidden="true"/>}

function restrictNurseView(data,nurseId){
 const patientIds=new Set(data.operations.nurseAssignments.filter(a=>a.nurse_id===nurseId&&a.active_status===true).map(a=>a.patient_id))
 data.patients=data.patients.filter(p=>patientIds.has(p.id)||p.source?.assigned_nurse_id===nurseId)
 data.nurses=data.nurses.map(n=>({id:n.id,name:n.name,status:n.status,source:{nurse_id:n.id,full_name:n.name,employment_status:n.status}}))
 data.shipments=[];data.audit=[]
 for(const [key,rows] of Object.entries(data.operations)){
  if(['supplyPlans','shipmentAllocations','shipmentEvents','inventory','distributionCenters','suppliers'].includes(key)){data.operations[key]=[];continue}
  if(key==='nurseAssignments'){data.operations[key]=rows.filter(a=>a.nurse_id===nurseId&&patientIds.has(a.patient_id));continue}
  if(Array.isArray(rows)&&rows.some(row=>Object.hasOwn(row,'patient_id')))data.operations[key]=rows.filter(row=>patientIds.has(row.patient_id))
 }
 return data
}


const API_BASE=(()=>{
 const configured=import.meta.env.VITE_API_URL
 if(!configured)throw new Error('Missing required frontend environment variable: VITE_API_URL')
 if(configured==='same-origin')return typeof window==='undefined'?'':window.location.origin
 try{const url=new URL(configured);if(import.meta.env.DEV&&['localhost','127.0.0.1'].includes(url.hostname)&&typeof window!=='undefined'&&!['localhost','127.0.0.1'].includes(window.location.hostname))url.hostname=window.location.hostname;return url.toString().replace(/\/$/,'')}catch{throw new Error('VITE_API_URL must be an absolute URL.')}
})()
let accessTokenMemory=localStorage.getItem('cc-token')||''
function discardInvalidSession(){
 if(!accessTokenMemory)return
 accessTokenMemory=''
 localStorage.removeItem('cc-token')
 localStorage.removeItem('cc-user')
 window.dispatchEvent(new Event('care-compass-session-invalid'))
}
async function apiFetch(url,options={}){
 const headers=new Headers(options.headers||{})
 const patientSimulator=typeof window!=='undefined'&&window.location.pathname==='/patient'
 const usesSession=Boolean(accessTokenMemory&&!patientSimulator)
 if(usesSession)headers.set('Authorization','Bearer '+accessTokenMemory)
 const response=await fetch(url,{...options,headers})
 if(response.status===401&&usesSession)discardInvalidSession()
 return response
}
const IOT_CONFIG_TIMEOUT_MS=30000
async function fetchWithTimeout(url,options={},timeoutMs=8000){
 const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),timeoutMs)
 try{return await apiFetch(url,{...options,signal:controller.signal})}catch(error){if(error.name==='AbortError')throw new Error('The command center did not respond in time. Check the connection before trying again.');throw error}finally{clearTimeout(timer)}
}
async function responseError(response,payload,fallback){
 const detail=payload?.detail
 if(typeof detail==='string')return detail
 if(detail&&typeof detail==='object')return detail.error||detail.message||detail.reason||fallback
 return payload?.error||payload?.message||fallback
}
async function loadDatabase(user){
 // The server returns only the datasets this signed-in role may read.
 const permitted=await apiFetch(`${API_BASE}/api/tables`)
 if(!permitted.ok)throw Error(`Could not load permitted datasets: ${permitted.status}`)
 const names=(await permitted.json()).tables||[]
 const pairs=await Promise.all(names.map(async n=>{const r=await apiFetch(`${API_BASE}/api/data/${n}?limit=50000`);if(!r.ok)throw Error(`Could not load ${n}: ${r.status}`);return [n,(await r.json()).rows||[]]}))
 const db=Object.fromEntries(pairs)
 for(const name of ['hospitals','patients','nurses','medical_devices','logistics_shipments','resilience_alerts','distribution_centers','suppliers','inventory','therapy_episodes','therapy_sessions','nurse_patient_assignment','device_patient_assignment','patient_supply_plan','shipment_patient_allocation','shipment_events','technician_master','device_alarms','service_tickets','work_orders','intervention_cases','recall_cases','firmware_campaigns','firmware_execution','audit_log','ticket_status_history','risk_register'])db[name]||=[]
 const hs=Object.fromEntries(db.hospitals.map(x=>[x.hospital_id,x])), ns=Object.fromEntries(db.nurses.map(x=>[x.nurse_id,x]))
 return {patients:db.patients.map(p=>({id:p.patient_id,name:[p.first_name,p.last_name].filter(Boolean).join(' '),age:p.age,facility:hs[p.hospital_id]?.hospital_name||p.hospital_id,risk:p.acuity_level||'Moderate',care:p.encounter_type||p.primary_condition||'Care pathway',nurse:ns[p.assigned_nurse_id]?.full_name||p.assigned_nurse_id||'Unassigned',status:p.discharge_status||'Active',detail:p.primary_condition||'Synthetic patient record',source:p})),shipments:db.logistics_shipments.map(x=>({id:x.shipment_id,origin:[x.origin_city,x.origin_state].filter(Boolean).join(', '),destination:[x.destination_city,x.destination_state].filter(Boolean).join(', '),item:x.supply_category||x.item_description,description:x.item_description,priority:x.priority,tracking:x.tracking_number,quantity:x.quantity,status:x.shipment_status||'Unknown',eta:x.estimated_delivery_utc||'Not available',risk:x.priority||'Moderate',source:x})),devices:db.medical_devices.map(x=>({id:x.device_id,name:[x.manufacturer,x.model,x.device_type].filter(Boolean).join(' '),facility:hs[x.hospital_id]?.hospital_name||x.hospital_id,unit:x.location_unit,health:x.health_score,status:x.operational_status,ticket:'See service tickets',technician:'Unassigned',source:x})),nurses:db.nurses.map(x=>({id:x.nurse_id,name:x.full_name,facility:hs[x.hospital_id]?.hospital_name||x.hospital_id,specialty:x.specialty,load:x.current_patient_load,capacity:x.patient_assignment_capacity,status:x.employment_status,source:x})),alerts:db.resilience_alerts.map(x=>({id:x.alert_id,title:x.title,facility:hs[x.hospital_id]?.hospital_name||x.affected_city||x.hospital_id,severity:x.severity||'Moderate',status:x.alert_status||'Active',type:x.alert_type,source:x})),audit:db.audit_log.map(a=>({id:a.audit_id,action:a.action,entity:a.entity_type+' '+a.entity_id,actor:a.performed_by,at:a.event_datetime_utc})).reverse(),operations:{therapyEpisodes:db.therapy_episodes,therapySessions:db.therapy_sessions,nurseAssignments:db.nurse_patient_assignment,deviceAssignments:db.device_patient_assignment,supplyPlans:db.patient_supply_plan,shipmentAllocations:db.shipment_patient_allocation,shipmentEvents:db.shipment_events,inventory:db.inventory,distributionCenters:db.distribution_centers,suppliers:db.suppliers,alarms:db.device_alarms,serviceTickets:db.service_tickets,workOrders:db.work_orders,interventions:db.intervention_cases,recalls:db.recall_cases,firmwareCampaigns:db.firmware_campaigns,firmwareExecution:db.firmware_execution,ticketHistory:db.ticket_status_history,riskRegister:db.risk_register},meta:{source:'PostgreSQL · Care Compass Synthetic Data',preview:false,sheetCount:32},hospitals:db.hospitals}
}


function IoTDevicePage(){
  const requestedPatientId=new URLSearchParams(window.location.search).get('patient_id')||'';
  const requestedIotToken=new URLSearchParams(window.location.search).get('iot_token')||'';
  const simulatorMode=window.location.pathname==='/patient'&&!requestedIotToken;
  const [iotToken,setIotToken]=useState(requestedIotToken);
  const [iotTokenPatientId,setIotTokenPatientId]=useState(requestedIotToken?requestedPatientId:'');
  const [patientId,setPatientId]=useState(requestedPatientId);
  const [patientSearch,setPatientSearch]=useState('');
  const [livePatients,setLivePatients]=useState([]);
  const [liveNurses,setLiveNurses]=useState([]);
  const [liveAssignments,setLiveAssignments]=useState([]);
  const [configLoading,setConfigLoading]=useState(true);
  const [configError,setConfigError]=useState('');
  const [tokenLoading,setTokenLoading]=useState(false);
  const [tokenError,setTokenError]=useState('');
  const assignedPatients=livePatients.filter(p=>`${p.first_name||''} ${p.last_name||''} ${p.patient_id||''}`.toLowerCase().includes(patientSearch.trim().toLowerCase()));
  const patient=livePatients.find(p=>p.patient_id===patientId);
  const assignment=liveAssignments.find(item=>item.patient_id===patientId);
  const nurseId=assignment?.nurse_id||'';
  const assignedNurse=liveNurses.find(n=>n.nurse_id===nurseId);
  useEffect(()=>{
    let live=true;
    const load=async()=>{try{
      const params=new URLSearchParams();if(simulatorMode)params.set('simulator','true');if(requestedIotToken){if(requestedPatientId)params.set('patient_id',requestedPatientId);params.set('iot_token',requestedIotToken)}
      // The unscoped operator list (every patient) takes several seconds to build,
      // so this call gets a longer limit than the 8 s default.
      const response=await fetchWithTimeout(`${API_BASE}/api/iot/config?${params}`,{},IOT_CONFIG_TIMEOUT_MS);
      const payload=await response.json();
      if(!response.ok)throw new Error(await responseError(response,payload,'Could not load live nurse assignments'));
      if(!live)return;
      const patients=payload.patients||[];
      const assignments=payload.assignments||[];
      setLivePatients(patients);setLiveNurses(payload.nurses||[]);setLiveAssignments(assignments);
      setPatientId(current=>{
        if(requestedIotToken)return patients.some(item=>item.patient_id===requestedPatientId)?requestedPatientId:(patients[0]?.patient_id||'');
        if(requestedPatientId&&patients.some(item=>item.patient_id===requestedPatientId))return requestedPatientId;
        return current&&patients.some(item=>item.patient_id===current)?current:(patients[0]?.patient_id||'');
      });
      setConfigError('');
    }catch(error){if(live)setConfigError(error.message||'Could not load live nurse assignments')}finally{if(live)setConfigLoading(false)}};
    load();const timer=setInterval(load,15000);return()=>{live=false;clearInterval(timer)};
  },[simulatorMode]);
  useEffect(()=>{
    if(!patientId||requestedIotToken||(!simulatorMode&&!accessTokenMemory))return;
    if(!nurseId){setIotToken('');setIotTokenPatientId('');setTokenError('');setTokenLoading(false);return}
    // Do not pair the newly selected patient with the previous patient's token
    // while the patient-specific QR token is being refreshed.
    setIotToken('');
    let live=true;
    setTokenLoading(true);setTokenError('');
    const endpoint=simulatorMode?'/api/iot/simulator-token':'/api/iot/qr-token';
    fetchWithTimeout(`${API_BASE}${endpoint}`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({patient_id:patientId})})
      .then(async response=>{const payload=await response.json();if(!response.ok)throw Error(payload.detail?.error||payload.detail||'Could not prepare patient session');if(live){setIotToken(payload.iot_token);setIotTokenPatientId(patientId)}})
      .catch(error=>{if(live){setTokenError(error.message||'Could not prepare patient session');setIotToken('')}})
      .finally(()=>{if(live)setTokenLoading(false)});
    return()=>{live=false};
  },[patientId,requestedIotToken,nurseId,simulatorMode]);
  useEffect(()=>{if(!assignedPatients.length||!patientId)return;const query=new URLSearchParams(window.location.search);if(query.get('patient_id')!==patientId){query.set('patient_id',patientId);window.history.replaceState(null,'',`${window.location.pathname}?${query.toString()}`)}},[patientId,assignedPatients.length]);
  const [severity,setSeverity]=useState('Critical');
  const [eventType,setEventType]=useState('Abnormal heart-rate threshold');
  const [observation,setObservation]=useState('Heart rate has exceeded the configured safety threshold. Immediate nurse assessment requested.');
  const [apiState,setApiState]=useState('connecting');
  const simulatorReady=apiState==='connected'&&!configLoading&&!configError&&!!patient&&!!assignment&&!!nurseId&&!tokenLoading&&!tokenError&&!!iotToken&&iotTokenPatientId===patientId;
  const [apiMessage,setApiMessage]=useState('Checking connection to the central command center…');
  const [sending,setSending]=useState(false);
  const [lastEvent,setLastEvent]=useState(null);
  const [voiceTranscript,setVoiceTranscript]=useState('');
  const [voiceState,setVoiceState]=useState('idle');
  const [messageStatus,setMessageStatus]=useState('');
  const [triggerStatus,setTriggerStatus]=useState('');
  const [triggerError,setTriggerError]=useState('');
  const triggerLock=useRef(false);
  // Use the laptop's LAN address for QR links when the app is opened via localhost.
  // When accessed through a deployed URL or LAN hostname, keep that origin unchanged.
  const QR_BASE_URL = typeof window === 'undefined'
    ? ''
    : (['localhost', '127.0.0.1'].includes(window.location.hostname)&&import.meta.env.VITE_QR_LAN_HOST
        ? window.location.origin.replace(window.location.hostname, import.meta.env.VITE_QR_LAN_HOST)
        : window.location.origin).replace(/\/$/, '');
  const patientPageUrl = patientId&&iotToken&&iotTokenPatientId===patientId
    ? `${QR_BASE_URL}/patient?patient_id=${encodeURIComponent(patientId)}&iot_token=${encodeURIComponent(iotToken)}`
    : '';
  const recognitionRef=useRef(null);
  const finalTranscriptRef=useRef('');
  const voiceStateRef=useRef('idle');
  const setVoice=(next)=>{voiceStateRef.current=next;setVoiceState(next)};
  useEffect(()=>{
    let live=true;
    // Bedside status needs this patient's QR token; polling without it is refused
    // for non-nursing roles and must not be mistaken for an expired session.
    const load=async()=>{if(!patientId||!iotToken||iotTokenPatientId!==patientId)return;try{const q=new URLSearchParams({patient_id:patientId,iot_token:iotToken});const r=await fetchWithTimeout(`${API_BASE}/api/device/messages?${q}`);if(r.ok){const j=await r.json();const latest=(j.rows||[])[0];if(live)setMessageStatus(latest?.message_status||'')}}catch{}};
    load();const t=setInterval(load,2500);return()=>{live=false;clearInterval(t)};
  },[patientId,iotToken,iotTokenPatientId]);
  useEffect(()=>{
    if(!lastEvent?.interventionId)return;
    let live=true;
    const checkAcknowledgement=async()=>{
      try{
        const response=await fetchWithTimeout(`${API_BASE}/api/data/intervention_cases?limit=50000&iot_token=${encodeURIComponent(iotToken)}`);
        if(!response.ok)return;
        const payload=await response.json();
        const intervention=(payload.rows||[]).find(row=>row.intervention_id===lastEvent.interventionId);
        if(live&&intervention){
          const status=String(intervention.status||'Assigned');
          setTriggerStatus(status);
          setMessageStatus(/acknowledged|in progress|completed|closed/i.test(status)?'Acknowledged':'Pending');
        }
      }catch{}
    };
    checkAcknowledgement();
    const timer=setInterval(checkAcknowledgement,2500);
    return()=>{live=false;clearInterval(timer)};
  },[lastEvent?.interventionId,iotToken]);

  const startVoice = () => {
    const SpeechRecognitionAPI =
      window.SpeechRecognition || window.webkitSpeechRecognition;

    if (!SpeechRecognitionAPI) {
      setVoice('unsupported');
      return;
    }

    if (recognitionRef.current) return;

    try {
      const recognition = new SpeechRecognitionAPI();
      recognition.lang = 'en-IN';
      recognition.continuous = true;
      recognition.interimResults = true;
      recognition.maxAlternatives = 1;

      finalTranscriptRef.current = '';
      setVoiceTranscript('');
      recognitionRef.current = recognition;

      recognition.onstart = () => setVoice('recording');
      recognition.onresult = (event) => {
        let interimTranscript = '';

        for (let i = event.resultIndex; i < event.results.length; i += 1) {
          const phrase = event.results[i][0]?.transcript || '';
          if (event.results[i].isFinal) {
            finalTranscriptRef.current +=
              (finalTranscriptRef.current ? ' ' : '') + phrase.trim();
          } else {
            interimTranscript += phrase;
          }
        }

        setVoiceTranscript(
          [finalTranscriptRef.current, interimTranscript.trim()]
            .filter(Boolean)
            .join(' ')
        );
      };

      recognition.onerror = (event) => {
        recognitionRef.current = null;
        const nextState =
          event.error === 'not-allowed' || event.error === 'service-not-allowed'
            ? 'permission'
            : event.error === 'no-speech'
              ? 'ready'
              : 'error';
        setVoice(nextState);
      };

      recognition.onend = () => {
        recognitionRef.current = null;
        setVoice((current) => (current === 'recording' ? 'ready' : current));
        setVoiceTranscript(finalTranscriptRef.current.trim());
      };

      recognition.start();
    } catch (error) {
      recognitionRef.current = null;
      setVoice('error');
      setApiMessage(
        'Voice recognition could not start: ' +
          (error?.message || 'browser error')
      );
    }
  };
  const stopVoice=()=>{
    const rec=recognitionRef.current;
    if(!rec)return;
    setVoice('stopping');
    try{rec.stop()}catch{
      recognitionRef.current=null;
      setVoice('ready');
      setVoiceTranscript(finalTranscriptRef.current.trim());
    }
  };
  const sendVoiceMessage=async()=>{
    if(!voiceTranscript.trim()||!patient)return;
    setVoiceState('sending');
    try{
      const r=await fetch(API_BASE+'/api/device/messages',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({patient_id:patient.patient_id,hospital_id:patient.hospital_id,assigned_nurse_id:nurseId,iot_token:iotToken,device_id:'CC-IOT-ICU-014',message_text:voiceTranscript,message_language:'en-IN'})});
      const j=await r.json();if(!r.ok)throw Error(j.detail?.error||'Message could not be sent');
      finalTranscriptRef.current='';setVoiceTranscript('');setVoice('sent');setMessageStatus('Pending');
    }catch(e){setApiMessage('Message not sent: '+e.message);setVoice('error')}
  };
  useEffect(()=>{
    let active=true;
    const check=async()=>{
      try{
        const res=await fetchWithTimeout(API_BASE+'/api/health',{},4000);
        if(!res.ok)throw new Error('FastAPI returned '+res.status);
        const health=await res.json();if(health.database!=='connected')throw new Error('PostgreSQL connection unavailable');if(active){setApiState('connected');setApiMessage('Care Compass API and PostgreSQL connected. Patient assignment is checked separately.');}
      }catch(e){if(active){setApiState('offline');setApiMessage(e.message+' · Start the configured backend service.');}}
    };
    check();const timer=setInterval(check,5000);
    return()=>{active=false;clearInterval(timer)};
  },[]);
  const send=async()=>{
    if(triggerLock.current||!patient||!nurseId||!iotToken||!simulatorReady||!eventType||!severity||!observation.trim())return;
    triggerLock.current=true;setTriggerError('');setTriggerStatus('Sending');
    setSending(true);
    try{
      const res=await fetchWithTimeout(API_BASE+'/api/iot/trigger',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({
        patient_id:patient.patient_id,hospital_id:patient.hospital_id,assigned_nurse_id:nurseId,
        risk_type:eventType,severity,device_id:'CC-IOT-ICU-014',device_name:'Bedside Patient Monitor CC-IOT-ICU-014',
        observation,therapy_episode_id:patient.therapy_episode_id||null,iot_token:iotToken,event_datetime_utc:new Date().toISOString()
      })},10000);
      const result=await res.json().catch(()=>({}));
      if(!res.ok)throw new Error(await responseError(res,result,'The central command center rejected the event'));
      if(!result.risk?.risk_id||!result.intervention?.intervention_id)throw new Error('The server response did not include the persisted risk and intervention IDs. Check the nurse queue before retrying.');
      setApiState('connected');setApiMessage('Trigger accepted and saved by PostgreSQL.');setMessageStatus('Pending');setTriggerStatus(result.intervention.status||'Assigned');
      setLastEvent({eventId:result.event_id,riskId:result.risk.risk_id,interventionId:result.intervention?.intervention_id,patient:patient.first_name+' '+patient.last_name,at:new Date().toLocaleTimeString(),deduplicated:!!result.deduplicated});
    }catch(e){setTriggerError(e.message||'Trigger failed. Check the connection and try again.');setApiMessage('Transmission failed: '+(e.message||'Unknown error'));setApiState(e.message?.includes('did not respond')?'offline':apiState);setTriggerStatus('Failed');}
    finally{triggerLock.current=false;setSending(false);}
  };
  return <div className="iot-standalone">
    <header className="iot-standalone-head">
      <div className="brand"><figure className="brand-plate"><BrandLogo className="company-logo"/></figure><div className="brand-divider"/><div><b>Care Compass</b><small>CONNECTED CARE NETWORK</small></div></div>
      <span className={'iot-connection '+(apiState==='connected'?'online':'offline')}><i/>{apiState==='connected'?'CONNECTED TO CENTRAL COMMAND':apiState==='connecting'?'CONNECTING…':'CENTRAL COMMAND OFFLINE'}</span>
      <a href="/" className="iot-back-link">Back to Care Compass ←</a>
    </header>
    <main className="iot-standalone-main">
      <div className="iot-kicker">PATIENT SUPPORT · SIMULATOR</div>
      <h1>Patient Emergency Support</h1>
      <p className="iot-intro"><b>This page is for the patient.</b> This is a simulator because no physical IoT device is connected. Use it to request help from your assigned nurse. Your request is sent to the Care Compass Nurse Command Center.</p>
      <div className="iot-device-layout">
        <section className="iot-device-visual panel">
          <div className="iot-device-top"><span className={'iot-led '+(messageStatus==='Acknowledged'?'acknowledged':'')}/><b>{messageStatus==='Acknowledged'?'YOUR NURSE ACKNOWLEDGED':triggerStatus==='Sending'?'SENDING REQUEST':triggerStatus==='Failed'?'REQUEST FAILED':'SIMULATOR READY'}</b><small>DEMO DEVICE</small></div>
          <img src="/iot-emergency-button.svg" alt="Patient emergency assistance simulator illustration"/>
          <div className="iot-device-caption"><b>PATIENT HELP REQUEST</b><span>Simulator · Sends a notification to your assigned nurse</span></div>
          <button className="iot-red-trigger" onClick={send} disabled={!simulatorReady||sending||!eventType||!severity||!observation.trim()} aria-live="polite">
            <span className="trigger-ring"><span/></span>
            <b>{sending?'TRANSMITTING…':'REQUEST NURSE ASSISTANCE'}</b>
            <small>{sending?'Sending event to the nurse command center…':apiState!=='connected'?'Waiting for API connection':configLoading?'Loading patient assignments…':configError?'Patient details need attention':!patient?'Select a patient':!nurseId?'No active nurse assignment':tokenLoading?'Preparing patient session…':tokenError||'Notify '+(assignedNurse?.full_name||'the assigned nurse')}</small>
          </button>
          {lastEvent&&<div className="iot-transmitted" role="status"><b><CheckCircle2 size={17}/> {lastEvent.deduplicated?'DUPLICATE SUPPRESSED':'EVENT TRANSMITTED'}</b><span>{lastEvent.eventId} · {lastEvent.at}</span><small>{lastEvent.deduplicated?'This patient/device alert was already recorded in the last 15 minutes. No duplicate was created.':'Risk '+lastEvent.riskId+' and intervention '+lastEvent.interventionId+' committed for '+lastEvent.patient+'.'}</small></div>}
          {triggerError&&<p className="iot-voice-warning" role="alert">{triggerError}</p>}
          <div className="iot-connection-detail">{apiMessage}</div>
        </section>
        <section className="iot-event-config panel">
          <div className="iot-section-label">YOUR CARE DETAILS</div>
          <h2>Patient information</h2>
          <label>Search patients</label>
          <input type="search" value={patientSearch} onChange={e=>{const value=e.target.value;setPatientSearch(value);const matches=livePatients.filter(p=>`${p.first_name||''} ${p.last_name||''} ${p.patient_id||''}`.toLowerCase().includes(value.trim().toLowerCase()));if(!matches.some(p=>p.patient_id===patientId))setPatientId(matches[0]?.patient_id||'')}} placeholder="Search by patient name or ID" disabled={configLoading||!!requestedIotToken}/>
          <label>Select patient</label>
          <select value={patientId} onChange={e=>setPatientId(e.target.value)} disabled={configLoading||!assignedPatients.length||!!requestedIotToken}>{assignedPatients.map(p=><option key={p.patient_id} value={p.patient_id}>{p.first_name} {p.last_name} · {p.patient_id}</option>)}</select>
          {configLoading&&<small>Loading patients and active nurse assignments…</small>}
          {configError&&<p className="iot-voice-warning" role="alert">{configError} · Retrying automatically every 15 seconds.</p>}
          {!configLoading&&!configError&&patient&&!assignment&&<p className="iot-voice-warning">No active nurse assignment is available for this patient.</p>}
          <div className="iot-payload-note"><Users size={16}/><span>Assigned nurse: <b>{assignedNurse?.full_name||'No active nurse assignment found'}</b>{assignedNurse?.specialty?' · '+assignedNurse.specialty:''}</span></div>
          <label>Device event</label><select value={eventType} onChange={e=>setEventType(e.target.value)}><option>Abnormal heart-rate threshold</option><option>Oxygen saturation below threshold</option><option>Blood pressure outside configured range</option><option>Patient deterioration detected</option><option>Missed critical observation</option></select>
          <label>Alert severity</label><select value={severity} onChange={e=>setSeverity(e.target.value)}><option>Critical</option><option>High</option></select>
          <label>Telemetry payload / observation</label><textarea rows="4" value={observation} onChange={e=>setObservation(e.target.value)}/>
          <div className="iot-payload-note"><Activity size={16}/><span>On trigger, FastAPI writes the patient risk, nurse intervention and device audit event in one database transaction.</span></div>
        </section>
      </div>
      <section className="iot-qr-panel panel">
        <div className="iot-qr-copy">
          <div className="iot-section-label">MOBILE BEDSIDE ACCESS</div>
          <h2>Open this patient trigger on your phone</h2>
          <p>Scan this QR code with your phone camera. It opens the same Care Compass patient support page, linked to the selected patient. Press the red help button on your phone to send the alert to the assigned nurse.</p>
          <div className="iot-qr-url"><span>{patientPageUrl}</span><button type="button" onClick={()=>navigator.clipboard?.writeText(patientPageUrl).catch(()=>{})}>Copy link</button></div>
        </div>
        <div className="iot-qr-image-wrap">
          {patientPageUrl?<QRCodeSVG value={patientPageUrl} size={220} marginSize={2} level="M" title={`Patient support link for ${patientId}`}/>:<div className="iot-qr-unavailable">Select a patient to generate QR</div>}
          <small>Scan with your phone camera</small>
        </div>
      </section>
      <section className="iot-voice-panel panel">
        <div className="iot-section-label">OPTIONAL PATIENT MESSAGE</div>
        <h2>Send a message to your nurse</h2>
        <p className="iot-voice-help">Click the microphone once to start speaking. Click it again when you are finished. Your words will appear below.</p>
        <button className={'iot-voice-hold '+(voiceState==='recording'?'recording':'')} onClick={()=>['recording','stopping'].includes(voiceState)?stopVoice():startVoice()} onContextMenu={e=>e.preventDefault()} aria-pressed={voiceState==='recording'}>
          <Mic size={25}/><b>{voiceState==='recording'?'LISTENING — CLICK TO FINISH':voiceState==='stopping'?'FINISHING…':'CLICK TO START SPEAKING'}</b><small>{voiceState==='recording'?'Speak naturally; click again when you finish':voiceState==='stopping'?'Saving the recognised words…':'Click once, speak, then click again'}</small>
        </button>
        {voiceState==='unsupported'&&<p className="iot-voice-warning">Voice recognition is not supported in this browser. Open this bedside device in Chrome or Edge and allow microphone access.</p>}
        {voiceState==='permission'&&<p className="iot-voice-warning">The browser blocked microphone speech recognition. Check microphone permission and ensure this page is served over HTTPS or localhost.</p>}
        {voiceState==='error'&&<p className="iot-voice-warning">Speech recognition stopped unexpectedly. Click the microphone to try again.</p>}
        <label className="iot-voice-label">Recognised message — review before sending</label>
        <textarea className="iot-voice-transcript" rows="3" value={voiceTranscript} onChange={e=>setVoiceTranscript(e.target.value)} placeholder="Your spoken words will appear here…"/>
        <button className="primary" disabled={!voiceTranscript.trim()||voiceState==='sending'} onClick={sendVoiceMessage}>{voiceState==='sending'?'SENDING…':'SEND MESSAGE TO NURSE'}</button>
        {voiceState==='sent'&&<div className="iot-message-sent">Message sent. The bedside indicator turns purple when the nurse acknowledges it.</div>}
        <div className={'iot-ack-indicator '+(messageStatus==='Acknowledged'?'acknowledged':'pending')}><i/>{messageStatus==='Acknowledged'?'NURSE ACKNOWLEDGED — PURPLE INDICATOR':'WAITING FOR NURSE ACKNOWLEDGEMENT'}</div>
      </section>
      <section className="iot-flow panel">
        <div className="iot-section-label">WHAT HAPPENS NEXT</div>
        <h2>Your request journey</h2>
        <div className="iot-flow-steps">
          <div><b>01</b><strong>You request help</strong><span>Your request is submitted</span></div>
          <div><b>02</b><strong>Care Compass</strong><span>Your request is recorded in the system</span></div>
          <div><b>03</b><strong>Your nurse is notified</strong><span>The assigned nurse sees your request</span></div>
          <div><b>04</b><strong>Clinical response</strong><span>Acknowledge · Attend · Resolve</span></div>
        </div>
      </section>
    </main>
  </div>;
}

function App({onSignOut,onBack}={}){
  const storedToken=localStorage.getItem('cc-token')||''
  if(accessTokenMemory!==storedToken)accessTokenMemory=storedToken
  const fetch=(url,options={})=>{
    const headers=new Headers(options.headers||{})
    const usesSession=Boolean(accessTokenMemory&&String(url).startsWith(API_BASE))
    if(usesSession)headers.set('Authorization','Bearer '+accessTokenMemory)
    return window.fetch(url,{...options,headers}).then(response=>{
      if(response.status===401&&usesSession)discardInvalidSession()
      return response
    })
  }
  const [user,setUser]=useState(()=>{if(!localStorage.getItem('cc-token'))return null;const stored=JSON.parse(localStorage.getItem('cc-user')||'null');return stored?.role==='Head Nurse'&&['0001','NUR0001'].includes(stored?.employeeId)?{...stored,name:'Emily Carter',employeeId:'NUR0001'}:stored})
  useEffect(()=>{
    const handleInvalidSession=()=>setUser(null)
    window.addEventListener('care-compass-session-invalid',handleInvalidSession)
    return()=>window.removeEventListener('care-compass-session-invalid',handleInvalidSession)
  },[])
  const [role,setRole]=useState('Administrator')
  const [tab,setTab]=useState('twin')
  const [data,setData]=useState(()=>{const saved=JSON.parse(localStorage.getItem('cc-data')||'null');return saved?{...initial,...saved,operations:{...initial.operations,...(saved.operations||{})}}:initial})
  const [query,setQuery]=useState('')
  const [filter,setFilter]=useState('All')
  const [selected,setSelected]=useState(null)
  const [modal,setModal]=useState(null)
  const [toast,setToast]=useState('')
  const toastTimer=useRef(0)
  const [dbStatus,setDbStatus]=useState('connecting')
  const [dbError,setDbError]=useState('')
  const [refreshKey,setRefreshKey]=useState(0)
  const [automationEvents,setAutomationEvents]=useState([])
  const [automationStatus,setAutomationStatus]=useState(null)
  const [automationLoading,setAutomationLoading]=useState(false)
  const [automationBusy,setAutomationBusy]=useState(false)
  const [automationError,setAutomationError]=useState('')
  const [scenarioBusy,setScenarioBusy]=useState('')
  const [scenarioResults,setScenarioResults]=useState({})
  const [h6Launch,setH6Launch]=useState(null)
  const [nurseFilter,setNurseFilter]=useState('All')
  const [headNurseFilter,setHeadNurseFilter]=useState('All')
  const [logisticsStage,setLogisticsStage]=useState('All')
  const [shipmentInsight,setShipmentInsight]=useState({loading:false,route:null,weather:null,origin:null,destination:null,routeError:'',error:''})
  const [nurseWeather,setNurseWeather]=useState({loading:false,visits:[],error:''})
  const [journeyRetry,setJourneyRetry]=useState(0)
  const [weatherPortalOpen,setWeatherPortalOpen]=useState(false)
  const activeNurseId=user?.nurseId||'NUR00017'
  useEffect(()=>{
    if(!user||tab!=='automation')return
    let live=true
    const load=async()=>{
      try{
        const moduleFilter=user.role==='Nurse'?'Nurse':user.role==='Logistics Manager'?'Logistics':''
        const suffix=moduleFilter?'?module='+encodeURIComponent(moduleFilter)+'&limit=200':'?limit=200'
        const [statusRes,eventsRes]=await Promise.all([
          fetch(API_BASE+'/api/automation/status'),
          fetch(API_BASE+'/api/automation/events'+suffix)
        ])
        if(!statusRes.ok||!eventsRes.ok)throw Error('Could not load automatic checks. Please confirm the command center is connected.')
        const [status,events]=await Promise.all([statusRes.json(),eventsRes.json()])
        if(live){setAutomationStatus(status);setAutomationEvents(events.rows||[]);setAutomationError('')}
      }catch(e){if(live)setAutomationError(e.message||'Automatic checks are temporarily unavailable.')}
      finally{if(live)setAutomationLoading(false)}
    }
    setAutomationLoading(true);load()
    const timer=setInterval(load,60000)
    return()=>{live=false;clearInterval(timer)}
  },[user?.role,tab,refreshKey])
  useEffect(()=>{
    if(selected?.type!=='logistics'){setShipmentInsight({loading:false,route:null,weather:null,origin:null,destination:null,routeError:'',error:''});return}
    const sh=selected.record?.source||{};
    const dc=(data.operations?.distributionCenters||[]).find(x=>x.distribution_center_id===sh.distribution_center_id);
    const hospital=(data.hospitals||[]).find(x=>x.hospital_id===(sh.destination_hospital_id||sh.hospital_id));
    const point=x=>({lat:Number(x?.latitude??x?.lat),lon:Number(x?.longitude??x?.lon??x?.long)});
    const valid=p=>validCoordinates(p.lat,p.lon);
    const originName=[dc?.city||sh.origin_city,dc?.state||sh.origin_state].filter(Boolean).join(', ');
    const destinationName=[hospital?.city||sh.destination_city,hospital?.state||sh.destination_state].filter(Boolean).join(', ');
    let cancelled=false,routeOrigin=null,routeDestination=null;
    setShipmentInsight({loading:true,route:null,weather:null,origin:null,destination:null,routeError:'',error:''});
    (async()=>{
      let originPoint=point(dc),destinationPoint=point(hospital),originApproximate=false,destinationApproximate=false,route=null,routeError='',error='';
      const geocode=async name=>{
        if(!name)return null;
        const response=await fetch('https://geocoding-api.open-meteo.com/v1/search?name='+encodeURIComponent(name)+'&count=1&language=en&format=json');
        if(!response.ok)throw Error('City-level location lookup failed.');
        const result=(await response.json()).results?.[0];
        return result?{lat:Number(result.latitude),lon:Number(result.longitude)}:null;
      };
      if(!valid(originPoint)){try{originPoint=await geocode(originName);originApproximate=Boolean(originPoint)}catch(e){error=e.message}}
      if(!valid(destinationPoint)){try{destinationPoint=await geocode(destinationName);destinationApproximate=Boolean(destinationPoint)}catch(e){error=error||e.message}}
      routeOrigin=valid(originPoint)?{coordinates:[originPoint.lat,originPoint.lon],label:dc?.name||'Shipment origin',precision:originApproximate?'Approximate recorded origin city; not a live vehicle location.':'Recorded distribution-center coordinates.',approximate:originApproximate}:null;
      routeDestination=valid(destinationPoint)?{coordinates:[destinationPoint.lat,destinationPoint.lon],label:hospital?.hospital_name||'Shipment destination',precision:destinationApproximate?'Approximate recorded destination city; not a patient or facility address.':'Recorded facility coordinates.',approximate:destinationApproximate}:null;
      if(routeOrigin&&routeDestination){
        try{
          const [olat,olon]=routeOrigin.coordinates,[dlat,dlon]=routeDestination.coordinates;
          const response=await fetch(`https://router.project-osrm.org/route/v1/driving/${olon},${olat};${dlon},${dlat}?overview=full&geometries=geojson&steps=false`);
          if(!response.ok)throw Error('Routing provider is unavailable.');
          const json=await response.json(),candidate=json.routes?.[0];
          if(json.code!=='Ok'||!candidate?.geometry?.coordinates?.length)throw Error('No driving route was returned.');
          const full=candidate.geometry.coordinates,stride=Math.max(1,Math.ceil(full.length/500));
          route={km:candidate.distance/1000,minutes:candidate.duration/60,geometry:full.filter((_,i)=>i===0||i===full.length-1||i%stride===0),approximate:originApproximate||destinationApproximate};
        }catch(e){routeError=e.message||'Driving route is unavailable.'}
      }else routeError=error||'Recorded origin or destination coordinates are unavailable.';
      const checkpoints=[];
      if(route?.geometry?.length>2){const line=route.geometry,sample=f=>line[Math.min(line.length-1,Math.floor(line.length*f))];checkpoints.push({label:'Origin',coordinates:routeOrigin.coordinates},{label:'Along route',coordinates:[sample(.5)[1],sample(.5)[0]]},{label:'Destination',coordinates:routeDestination.coordinates})}
      else if(routeDestination)checkpoints.push({label:'Destination',coordinates:routeDestination.coordinates});
      const weatherResults=await Promise.all(checkpoints.map(async p=>{
        try{
          const params=new URLSearchParams({latitude:String(p.coordinates[0]),longitude:String(p.coordinates[1]),hourly:'temperature_2m,relative_humidity_2m,precipitation_probability,precipitation,wind_speed_10m,wind_gusts_10m,visibility,weather_code,thunderstorm_probability',forecast_days:'3',timezone:'UTC'});
          const response=await fetch('https://api.open-meteo.com/v1/forecast?'+params);
          if(!response.ok)throw Error('Forecast unavailable');
          const json=await response.json(),times=json.hourly?.time||[];
          const forecast=times.map((t,i)=>({time:weatherDate(t).toISOString(),temp:Number(json.hourly.temperature_2m?.[i]),humidity:Number(json.hourly.relative_humidity_2m?.[i]),rain:Number(json.hourly.precipitation_probability?.[i]),mm:Number(json.hourly.precipitation?.[i]),wind:Number(json.hourly.wind_speed_10m?.[i]),gust:Number(json.hourly.wind_gusts_10m?.[i]),visibility:Number(json.hourly.visibility?.[i]),thunder:Number(json.hourly.thunderstorm_probability?.[i]),code:Number(json.hourly.weather_code?.[i])})).filter(x=>weatherDate(x.time)>=new Date()).slice(0,24);
          return {...p,forecast,error:''};
        }catch(e){return {...p,forecast:[],error:e.message||'Forecast unavailable.'}}
      }));
      const weather=weatherResults.find(x=>x.label==='Destination')?.forecast||[];
      const routeWeather=weatherResults.map(p=>({label:p.label,forecast:p.forecast.slice(0,8),error:p.error}));
      const routeRisk=weatherResults.some(p=>p.forecast.some(w=>w.rain>=60||w.wind>=45||w.gust>=65||w.thunder>=40||(w.visibility>0&&w.visibility<1000)||w.code>=95));
      if(!weather.length&&!error)error=weatherResults[0]?.error||'No weather forecast is available for the recorded destination.';
      if(!cancelled)setShipmentInsight({loading:false,route,weather,routeWeather,routeRisk,origin:routeOrigin,destination:routeDestination,routeError,error});
    })().catch(e=>{if(!cancelled)setShipmentInsight({loading:false,route:null,weather:null,origin:routeOrigin,destination:routeDestination,routeError:e.message||'Journey route unavailable.',error:e.message||'Weather forecast unavailable.'})});
    return()=>{cancelled=true};
  },[selected?.type,selected?.record?.id,refreshKey,data.operations.distributionCenters,data.hospitals,journeyRetry]);
  useEffect(()=>{
    if(!['Nurse','Head Nurse'].includes(user?.role))return;
    let cancelled=false;
    const headNurse=user.role==='Head Nurse';
    const sessions=(data.operations.therapySessions||[]).filter(x=>String(x.delivery_mode||'').toLowerCase().includes('home')&&!['Completed','Cancelled','Missed'].includes(String(x.session_status||'')));
    const assignments=data.operations.nurseAssignments||[];
    const ready=sessions.map(visit=>{
      const patient=data.patients.find(p=>p.id===visit.patient_id);
      if(!patient)return null;
      const activeAssignments=assignments.filter(a=>a.patient_id===visit.patient_id&&String(a.active_status).toLowerCase()!=='false');
      const assignment=headNurse
        ?activeAssignments.find(a=>a.nurse_id===patient.source?.assigned_nurse_id)||activeAssignments[0]
        :activeAssignments.find(a=>a.nurse_id===activeNurseId);
      return assignment?{...visit,patient,assignedNurseId:assignment.nurse_id,assignmentHospitalId:assignment.hospital_id}:null;
    }).filter(Boolean).slice(0,8);
    if(!ready.length){setNurseWeather({loading:false,visits:[],error:sessions.length?'No active assigned home visit with patient context is available for this role.':'No upcoming home visits are currently recorded.'});return}
    setNurseWeather({loading:true,visits:[],error:''});
    const asCoordinates=(record,prefix='')=>{
      const lat=Number(record?.[`${prefix}latitude`]??record?.[`${prefix}lat`]);
      const lon=Number(record?.[`${prefix}longitude`]??record?.[`${prefix}lon`]);
      return validCoordinates(lat,lon)?[lat,lon]:null;
    };
    async function geocodeCity(city,state){
      if(!city)return null;
      const query=[city,state].filter(Boolean).join(', ');
      const response=await fetch(`https://geocoding-api.open-meteo.com/v1/search?name=${encodeURIComponent(query)}&count=1&language=en&format=json`);
      if(!response.ok)throw Error('Location lookup is unavailable.');
      const json=await response.json(),hit=json.results?.[0];
      const point=hit?asCoordinates({latitude:hit.latitude,longitude:hit.longitude}):null;
      return point?{coordinates:point,precision:'Approximate city location; not the patient home address.',approximate:true}:null;
    }
    async function forecastAt(point,visitTime){
      const [latitude,longitude]=point;
      const params=new URLSearchParams({latitude:String(latitude),longitude:String(longitude),hourly:'temperature_2m,relative_humidity_2m,precipitation_probability,precipitation,wind_speed_10m,wind_gusts_10m,visibility,weather_code,thunderstorm_probability',forecast_days:'3',timezone:'UTC'});
      const response=await fetch(`https://api.open-meteo.com/v1/forecast?${params}`);
      if(!response.ok)throw Error('Weather forecast is unavailable.');
      const json=await response.json(),hourly=json.hourly||{},times=hourly.time||[];
      if(!times.length)throw Error('The weather provider returned no hourly forecast.');
      const target=new Date(visitTime),index=times.reduce((best,time,i)=>Math.abs(weatherDate(time)-target)<Math.abs(weatherDate(times[best])-target)?i:best,0);
      if(Math.abs(weatherDate(times[index])-target)>90*60*1000)throw Error('The scheduled visit falls outside the available hourly forecast window.');
      const value=(key,i=index)=>{const n=Number(hourly[key]?.[i]);return Number.isFinite(n)?n:null};
      const observation={time:weatherDate(times[index]).toISOString(),temp:value('temperature_2m'),humidity:value('relative_humidity_2m'),rain:value('precipitation_probability'),mm:value('precipitation'),wind:value('wind_speed_10m'),gust:value('wind_gusts_10m'),visibility:value('visibility'),thunder:value('thunderstorm_probability'),code:value('weather_code')};
      const complete=[observation.rain,observation.wind,observation.gust,observation.visibility,observation.thunder,observation.code].every(Number.isFinite);
      const risk=complete?(observation.rain>=60||observation.wind>=45||observation.gust>=65||observation.thunder>=40||(observation.visibility>0&&observation.visibility<1000)||observation.code>=95):null;
      const hourlyForecast=times.map((time,i)=>({time:weatherDate(time).toISOString(),temp:value('temperature_2m',i),rain:value('precipitation_probability',i),wind:value('wind_speed_10m',i),gust:value('wind_gusts_10m',i),code:value('weather_code',i)})).slice(Math.max(0,index-2),index+6);
      const safer=times.map((time,i)=>({time:weatherDate(time).toISOString(),rain:value('precipitation_probability',i),wind:value('wind_speed_10m',i),gust:value('wind_gusts_10m',i),visibility:value('visibility',i),thunder:value('thunderstorm_probability',i),code:value('weather_code',i)}))
        .filter(x=>weatherDate(x.time)>visitTime&&[x.rain,x.wind,x.gust,x.visibility,x.thunder,x.code].every(Number.isFinite)&&x.rain<40&&x.wind<30&&x.gust<45&&x.thunder<20&&x.visibility>=1500&&x.code<95).slice(0,1)[0];
      return {observation,risk,hourlyForecast,safer};
    }
    (async()=>{
      const results=await Promise.all(ready.map(async visit=>{
        const patient=visit.patient.source||{},hospital=data.hospitals.find(h=>h.hospital_id===patient.hospital_id);
        const nurse=data.nurses.find(n=>n.id===visit.assignedNurseId);
        const nurseAssignment=assignments.find(a=>a.nurse_id===visit.assignedNurseId&&a.patient_id===visit.patient_id&&a.hospital_id===patient.hospital_id&&String(a.active_status).toLowerCase()!=='false');
        const originHospital=data.hospitals.find(h=>h.hospital_id===(nurse?.source?.hospital_id||nurseAssignment?.hospital_id||visit.assignmentHospitalId));
        const nurseGps=asCoordinates(nurse?.source||{});
        const facilityPoint=asCoordinates(originHospital||{});
        const origin=nurseGps?{coordinates:nurseGps,label:'Nurse location',precision:'Recorded nurse coordinates.',sourceType:'nurse_position'}:facilityPoint?{coordinates:facilityPoint,label:originHospital.hospital_name||'Assigned facility',precision:'Assigned-facility coordinates; this is not a live nurse position.',sourceType:'assigned_facility'}:null;
        let location=asCoordinates(patient)?{coordinates:asCoordinates(patient),label:'Patient visit location',precision:'Recorded patient coordinates.',approximate:false}:null;
        const patientCity=String(patient.city||'').trim(),patientState=String(patient.state||'').trim();
        const hospitalCity=String(hospital?.city||'').trim(),hospitalState=String(hospital?.state||'').trim();
        const locationLabel=patientCity?[patientCity,patientState].filter(Boolean).join(', '):hospitalCity?[hospitalCity,hospitalState].filter(Boolean).join(', '):'Location unavailable';
        let locationError='';
        try{
          if(!location){
            const usePatientCity=Boolean(patientCity);
            const approximate=await geocodeCity(usePatientCity?patientCity:hospitalCity,usePatientCity?patientState:hospitalState);
            if(approximate)location={...approximate,label:locationLabel,precision:usePatientCity?approximate.precision:'Approximate hospital-city reference; not a patient residence.'};
            else locationError=patientCity||hospitalCity?'The recorded city could not be geocoded.':'No patient or facility city is recorded.';
          }
        }catch(error){locationError=error.message||'Location lookup failed.';}
        if(!location)location={coordinates:null,label:locationLabel,precision:patientCity?'Recorded patient city; a map location could not be resolved.':hospitalCity?'Recorded hospital city; not a patient residence. Map location could not be resolved.':'No location record is available.',approximate:true};
        let route=null,routeError='';
        if(!origin)routeError='No reliable nurse or assigned-facility origin coordinates are available.';
        else if(!location.coordinates)routeError=locationError||'Destination coordinates are unavailable.';
        if(origin&&location.coordinates){
          try{
            const [olat,olon]=origin.coordinates,[dlat,dlon]=location.coordinates;
            const response=await fetch(`https://router.project-osrm.org/route/v1/driving/${olon},${olat};${dlon},${dlat}?overview=full&geometries=geojson&steps=false`);
            if(!response.ok)throw Error('Routing provider unavailable.');
            const json=await response.json(),path=json.routes?.[0];
            if(json.code!=='Ok'||!path?.geometry?.coordinates?.length)throw Error('No driving route was returned.');
            const fullGeometry=path.geometry.coordinates,stride=Math.max(1,Math.ceil(fullGeometry.length/500));
            const geometry=fullGeometry.filter((_,i)=>i===0||i===fullGeometry.length-1||i%stride===0);
            route={distanceKm:path.distance/1000,minutes:path.duration/60,geometry,approximate:location.approximate===true||origin.sourceType==='assigned_facility'};
          }catch(error){routeError=error.message||'Driving route unavailable.';}
        }
        const target=new Date(visit.scheduled_datetime_utc),visitTime=Number.isNaN(target.valueOf())?new Date():target;
        let forecast=null,forecastError='';
        if(location.coordinates){try{forecast=await forecastAt(location.coordinates,visitTime)}catch(error){forecastError=error.message||'Weather forecast unavailable.';}}
        else forecastError=locationError||'Weather cannot be queried without a resolved location.';
        const routeWeather=[];
        if(route?.geometry?.length>2){
          const sample=(fraction)=>route.geometry[Math.min(route.geometry.length-1,Math.floor(route.geometry.length*fraction))];
          const checkpoints=[{label:'Origin area',coordinates:origin.coordinates},{label:'Route midpoint',coordinates:[sample(.5)[1],sample(.5)[0]]},{label:'Visit area',coordinates:location.coordinates}];
          const checks=await Promise.all(checkpoints.map(async point=>{if(point.label==='Visit area')return {...point,weather:forecast};try{return {...point,weather:await forecastAt(point.coordinates,visitTime)}}catch{return {...point,weather:null}}}));
          routeWeather.push(...checks);
        }
        const observation=forecast?.observation||null;
        const factors=[];
        if(observation?.rain>=60)factors.push(`Precipitation chance ${observation.rain}% (review threshold 60%).`);
        if(observation?.wind>=45)factors.push(`Wind ${observation.wind} km/h (review threshold 45 km/h).`);
        if(observation?.gust>=65)factors.push(`Wind gusts ${observation.gust} km/h (review threshold 65 km/h).`);
        if(observation?.thunder>=40)factors.push(`Thunderstorm probability ${observation.thunder}% (review threshold 40%).`);
        if(observation?.visibility>0&&observation.visibility<1000)factors.push(`Visibility ${observation.visibility} m (review threshold below 1,000 m).`);
        if(observation?.code>=95)factors.push('Thunderstorm conditions are forecast (weather code 95 or above).');
        return {...visit,origin,location,locationError,route,routeError,forecast:observation,risk:forecast?.risk??null,riskFactors:factors,safer:forecast?.safer||null,hourlyForecast:forecast?.hourlyForecast||[],forecastError,routeWeather};
      }));
      if(!cancelled)setNurseWeather({loading:false,visits:results,error:''});
    })().catch(error=>{if(!cancelled)setNurseWeather({loading:false,visits:[],error:error.message||'Weather journey data is unavailable.'});});
    return()=>{cancelled=true};
  },[user?.role,activeNurseId,data.operations.therapySessions,data.operations.nurseAssignments,data.patients,data.hospitals,data.nurses,journeyRetry]);
  const [triggerPatientId,setTriggerPatientId]=useState('PAT000004')
  const [triggerSeverity,setTriggerSeverity]=useState('Critical')
  const [triggerType,setTriggerType]=useState('Deteriorating patient condition')
  const [triggerNote,setTriggerNote]=useState('Heart rate above configured threshold; immediate clinical reassessment required.')
  const [workflowBusy,setWorkflowBusy]=useState(false)
  const [emergencyAlert,setEmergencyAlert]=useState(null)
  const [urgentToast,setUrgentToast]=useState(null)
  const [urgentToastVisible,setUrgentToastVisible]=useState(false)
  const [emergencyStep,setEmergencyStep]=useState(0)
  const [emergencyNote,setEmergencyNote]=useState('')
  const [emergencyBusy,setEmergencyBusy]=useState(false)
  const [deviceMessages,setDeviceMessages]=useState([])
  const [leaveRequests,setLeaveRequests]=useState([])
  const [leaveStart,setLeaveStart]=useState('')
  const [leaveEnd,setLeaveEnd]=useState('')
  const [coverNurseId,setCoverNurseId]=useState('')
  const [leaveBusy,setLeaveBusy]=useState(false)
  const emergencySeen=useRef(new Set())
  useEffect(()=>{if(window.location.pathname==='/iot-device'||!user)return;let live=true;setDbStatus('connecting');setDbError('');fetchWithTimeout(`${API_BASE}/api/health`,{},4000).then(async response=>{const result=await response.json();if(!response.ok||result.database!=='connected')throw Error(result.detail?.message||'PostgreSQL connection unavailable');if(live){setDbStatus('connected');setDbError('')}}).catch(error=>{if(live){setDbStatus('offline');setDbError(error.message)}});loadDatabase(user).then(remote=>{if(live){emergencySeen.current=new Set(remote.operations.riskRegister.map(r=>r.risk_id));setData(remote)}}).catch(()=>{});return()=>{live=false}},[refreshKey,user?.role])
  const refreshDatabase=()=>setRefreshKey(x=>x+1)
  useEffect(()=>{
    if(window.location.pathname==='/iot-device'||user?.role!=='Nurse')return;
    let live=true;
    const load=async()=>{try{const r=await fetch(`${API_BASE}/api/device/messages?nurse_id=${encodeURIComponent(activeNurseId)}`);if(r.ok){const j=await r.json();if(live)setDeviceMessages(j.rows||[])}}catch{}};
    load();const t=setInterval(load,2500);return()=>{live=false;clearInterval(t)};
  },[user?.role,activeNurseId,refreshKey]);

  useEffect(()=>{
    if(['/iot-device','/patient'].includes(window.location.pathname)||!['Nurse','Head Nurse'].includes(user?.role))return;
    let live=true;
    const leaveUrl=user?.role==='Head Nurse'?`${API_BASE}/api/nurse-leave`:`${API_BASE}/api/nurse-leave?nurse_id=${encodeURIComponent(activeNurseId)}`;
    const load=async()=>{try{const r=await fetch(leaveUrl);if(r.ok){const j=await r.json();if(live)setLeaveRequests(j.rows||[])}}catch{}};
    load();const t=setInterval(load,8000);return()=>{live=false;clearInterval(t)};
  },[user?.role,activeNurseId,refreshKey]);
  async function sendLeaveRequest(){
    if(!leaveStart||!leaveEnd||!coverNurseId){notify('Choose leave dates and a covering nurse');return}
    const cover=data.nurses.find(n=>n.id===coverNurseId);
    if(!cover){notify('Covering nurse not found');return}
    setLeaveBusy(true);
    try{
      const r=await fetch(API_BASE+'/api/nurse-leave',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({requesting_nurse_id:activeNurseId,cover_nurse_id:coverNurseId,leave_start:leaveStart,leave_end:leaveEnd,patients_to_cover:assignedNursePatients.length,sessions_to_cover:nurseSessions.length})});
      const j=await r.json();if(!r.ok)throw Error(j.detail?.error||'Could not send leave request');
      setLeaveRequests(v=>[j.request,...v]);notify('Coverage request sent to '+cover.name+' for approval');
    }catch(e){notify('Leave request failed: '+e.message)}finally{setLeaveBusy(false)}
  }
  async function decideLeaveRequest(item,decision){
    try{
      const r=await fetch(API_BASE+'/api/nurse-leave/'+encodeURIComponent(item.leave_request_id)+'/decision',{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({decision})});
      const j=await r.json();if(!r.ok)throw Error(j.detail?.error||'Could not save decision');
      setLeaveRequests(v=>v.map(x=>x.leave_request_id===item.leave_request_id?j.request:x));notify('Leave coverage '+decision);
    }catch(e){notify('Decision failed: '+e.message)}
  }
  async function acknowledgeDeviceMessage(message){
    try{
      const r=await fetch(`${API_BASE}/api/device/messages/${encodeURIComponent(message.message_id)}/acknowledge`,{method:'PATCH',headers:{}});
      const j=await r.json();if(!r.ok)throw Error(j.detail?.error||'Acknowledgement failed');
      setDeviceMessages(v=>v.map(x=>x.message_id===message.message_id?j.message:x));
      notify('Patient message acknowledged. Bedside indicator is now purple.');
    }catch(e){notify('Could not acknowledge message: '+e.message)}
  }
  // Keep the open module inside the signed-in role's modules (for example after a restored session).
  useEffect(()=>{if(!user)return;const tabs=allowedTabs(user.role);if(tabs.length&&!tabs.includes(tab))setTab(tabs[0])},[user?.role,tab])
  useEffect(()=>{if(window.location.pathname==='/iot-device'||user?.role!=='Nurse')return;let stopped=false;const poll=async()=>{try{const [riskRes,intRes]=await Promise.all([apiFetch(`${API_BASE}/api/data/risk_register?limit=50000`),apiFetch(`${API_BASE}/api/data/intervention_cases?limit=50000`)]);if(!riskRes.ok||!intRes.ok)throw Error('Nurse alert refresh failed');const [riskJson,intJson]=await Promise.all([riskRes.json(),intRes.json()]);const riskRows=riskJson.rows||[];const fresh=riskRows.filter(r=>!emergencySeen.current.has(r.risk_id));riskRows.forEach(r=>emergencySeen.current.add(r.risk_id));const assignedIds=new Set(data.operations.nurseAssignments.filter(a=>a.nurse_id===activeNurseId&&a.active_status===true).map(a=>a.patient_id));const urgent=fresh.filter(r=>['Critical','High'].includes(r.severity)&&assignedIds.has(r.patient_id)&&!['Closed','Resolved'].includes(r.status));if(urgent.length&&!stopped){setUrgentToast(urgent[0]);setUrgentToastVisible(true);setTimeout(()=>setUrgentToastVisible(false),6500)}if(!stopped)setData(prev=>({...prev,operations:{...prev.operations,riskRegister:riskRows,interventions:intJson.rows||[]}}))}catch(e){if(!stopped){console.warn('Nurse alert refresh failed; primary PostgreSQL connection status is unchanged:',e.message)}}};const timer=setInterval(poll,2500);return()=>{stopped=true;clearInterval(timer)}},[user?.role,activeNurseId,data.operations.nurseAssignments])
  function getEmergencyIntervention(alert){
    if(!alert)return null;
    const candidates=data.operations.interventions.filter(item=>item.patient_id===alert.patient_id&&item.assigned_nurse_id===activeNurseId&&!/completed|closed|resolved/i.test(item.status||''));
    const linkedId=String(alert.id||alert.risk_id||'').replace(/^RSK-IOT-/,'INT-IOT-');
    return candidates.find(item=>item.intervention_id===linkedId)||candidates.sort((a,b)=>new Date(b.created_datetime_utc||0)-new Date(a.created_datetime_utc||0))[0]||null;
  }
  async function advanceEmergency(action,patches){
    if(!emergencyAlert)return;setEmergencyBusy(true);
    try{
      if(dbStatus!=='connected')throw Error('PostgreSQL is offline.');
      if(!patches.length)throw Error('No active intervention assigned to your nurse account was found for this alert.');
      const saved=[];
      for(const item of patches){
        const res=await fetch(`${API_BASE}/api/data/${item.table}/${encodeURIComponent(item.id)}`,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify(item.patch)});
        if(!(res.headers.get('content-type')||'').includes('application/json')){await res.text();throw Error(`Response service returned non-JSON (HTTP ${res.status}).`)}
        let body;try{body=await res.json()}catch{throw Error(`Response service returned invalid JSON (HTTP ${res.status}).`)}
        if(!res.ok){const detail=body?.detail;throw Error((typeof detail==='string'?detail:detail?.error||detail?.message)||body?.error||'Could not save response step')}
        if(!body.row)throw Error('The server did not confirm the saved response record.');
        saved.push({table:item.table,row:body.row});
      }
      setData(prev=>{
        const operations={...prev.operations};
        for(const item of saved){
          const key=item.table==='risk_register'?'riskRegister':item.table==='intervention_cases'?'interventions':null;
          const idKey=item.table==='risk_register'?'risk_id':'intervention_id';
          if(key)operations[key]=operations[key].map(row=>row[idKey]===item.row[idKey]?item.row:row);
        }
        return {...prev,operations};
      });
      const savedRisk=saved.find(item=>item.table==='risk_register')?.row;
      if(savedRisk)setEmergencyAlert(current=>current?{...current,...savedRisk,id:savedRisk.risk_id,title:savedRisk.risk_type}:current);
      notify(action+(action.includes('note captured')?' (not persisted to clinical record)':' and saved to PostgreSQL'));setEmergencyStep(s=>s+1);refreshDatabase();
      if(action==='Patient stabilised and case resolved'){setEmergencyAlert(null);setEmergencyStep(0);setEmergencyNote('')}
    }catch(e){notify('Response step failed: '+e.message)}finally{setEmergencyBusy(false)}
  }

  async function runScenario(id){
    setScenarioBusy(id)
    try{
      const response=await fetch(`${API_BASE}/api/scenarios/${id}/execute`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({})})
      const result=await response.json()
      if(!response.ok)throw Error(result.detail?.message||result.detail?.error||result.error||'Scenario execution failed')
      setScenarioResults(prev=>({...prev,[id]:result}))
      notify(`${id} completed and verified`)
      refreshDatabase()
    }catch(e){setScenarioResults(prev=>({...prev,[id]:{status:'error',message:e.message}}));notify(`${id} failed: ${e.message}`)}
    finally{setScenarioBusy('')}
  }


  const canUseSarah=user?.role==='Head Nurse'&&user?.employeeId==='NUR0001'
  const activeEmergencyIntervention=getEmergencyIntervention(emergencyAlert)
  const allowed=allowedTabs(user?.role||role)
  const current=modules.find(m=>m[0]===tab)||modules[0]
  const navModules=modules.filter(m=>allowed.includes(m[0]))
  const navIndex=Math.max(0,navModules.findIndex(m=>m[0]===tab))
  const log=(action,entity)=>({id:Date.now(),action,entity,actor:user?.name||'Demo Administrator',at:new Date().toISOString()})

  function notify(s){setToast(s);clearTimeout(toastTimer.current);toastTimer.current=setTimeout(()=>setToast(''),2800)}
  function persist(next){setData(next);if(dbStatus!=='connected')localStorage.setItem('cc-data',JSON.stringify(next))}
  function go(id){setTab(id);setQuery('');setFilter('All');setSelected(null);window.scrollTo({top:0,behavior:'smooth'})}
  async function refreshAutomation(){
    setAutomationBusy(true)
    try{
      const response=await fetch(API_BASE+'/api/automation/run',{method:'POST'})
      const result=await response.json()
      if(!response.ok)throw Error(result.detail||'Could not complete the automatic check')
      setRefreshKey(v=>v+1)
      notify('Automatic checks completed. The latest results are shown below.')
    }catch(e){notify('Could not run checks: '+e.message)}
    finally{setAutomationBusy(false)}
  }
  async function acknowledgeAutomation(event){
    try{
      const response=await fetch(API_BASE+'/api/automation/events/'+event.event_id+'/acknowledge',{method:'POST'})
      const result=await response.json()
      if(!response.ok)throw Error(result.detail||'Could not mark this item as reviewed')
      setAutomationEvents(items=>items.map(item=>item.event_id===event.event_id?{...item,...result}:item))
      setAutomationStatus(status=>status?{...status,open:Math.max(0,Number(status.open||0)-1)}:status)
      notify('Marked as reviewed.')
    }catch(e){notify('Could not update this item: '+e.message)}
  }
  async function changeHeadNurseStatus(nurse,nextStatus){
    const previous=nurse.status;
    if(dbStatus==='connected'){
      try{const r=await fetch(`${API_BASE}/api/data/nurses/${encodeURIComponent(nurse.id)}`,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({employment_status:nextStatus})});const j=await r.json();if(!r.ok)throw Error(j.detail?.error||j.error||'Could not update nurse availability');setData(prev=>({...prev,nurses:prev.nurses.map(x=>x.id===nurse.id?{...x,status:nextStatus,source:{...x.source,employment_status:nextStatus}}:x)}));notify(`${nurse.name} marked ${nextStatus.toLowerCase()} and saved`);return}catch(e){notify('Update failed: '+e.message);return}
    }
    setData(prev=>({...prev,nurses:prev.nurses.map(x=>x.id===nurse.id?{...x,status:nextStatus,source:{...x.source,employment_status:nextStatus}}:x)}));notify(`${nurse.name}: ${previous} → ${nextStatus} (demo preview only; database is offline)`)
  }
  function signOut(){if(onSignOut){onSignOut();return}localStorage.removeItem('cc-user');localStorage.removeItem('cc-token');accessTokenMemory='';setUser(null)}
  async function persistWorkflowAction({table,id,patch,action,event}){
    setWorkflowBusy(true)
    try{
      if(dbStatus!=='connected')throw Error('PostgreSQL is offline. Connect the API before saving operational actions.')
      const isShipment=table==='logistics_shipments'
      const endpoint=isShipment
        ?`${API_BASE}/api/logistics/shipments/${encodeURIComponent(id)}/transition`
        :`${API_BASE}/api/data/${table}/${encodeURIComponent(id)}`
      const response=await fetch(endpoint,{
        method:isShipment?'POST':'PATCH',
        headers:{'Content-Type':'application/json'},
        body:JSON.stringify(isShipment?patch:patch)
      })
      const body=await response.json()
      if(!response.ok)throw Error(body.detail?.error||body.error||'Could not save workflow action')
      if(event&&!isShipment){
        const er=await fetch(`${API_BASE}/api/data/shipment_events`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({shipment_event_id:'SHE_UI_'+Date.now(),shipment_id:event.shipment_id,event_status:event.event_status,event_datetime_utc:new Date().toISOString(),recorded_by:user?.name||'Logistics Manager',scenario_id:null})})
        const eb=await er.json();if(!er.ok)throw Error(eb.detail?.error||eb.error||'Shipment event could not be recorded')
      }
      await refreshDatabase();notify(action+' saved to PostgreSQL');setSelected(null)
    }catch(e){notify('Action not saved: '+e.message)}finally{setWorkflowBusy(false)}
  }
  async function update(collection,id,patch,action){
    const dbUpdate=recordUpdatePayload(accessPolicy,collection,patch)
    try{if(dbStatus==='connected'&&dbUpdate){const response=await fetch(`${API_BASE}/api/data/${dbUpdate.table}/${encodeURIComponent(id)}`,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify(dbUpdate.body)});if(!response.ok){const failure=await response.json();throw Error(failure.detail?.error||failure.error||'Database update failed')}}
    const next={...data,[collection]:data[collection].map(x=>x.id===id?{...x,...patch}:x),audit:[log(action,id),...data.audit]};persist(next);setSelected(null);setModal(null);notify(action+(dbStatus==='connected'?' saved to PostgreSQL':' saved locally; database offline'));if(dbStatus==='connected')refreshDatabase()
    }catch(e){notify('Could not save: '+e.message)}
  }
  async function createAlert(){
    const a={alert_id:'ALT-'+Date.now(),hospital_id:(data.hospitals||workbook.hospitals)[0]?.hospital_id,alert_type:'Operational',severity:modal.severity||'Moderate',alert_status:'Active',title:modal.title||'New operational alert',description:'Created from Care Compass UI',affected_city:modal.facility||'Network-wide',affected_state:'NA',affected_zip:'00000',start_datetime_utc:new Date().toISOString(),end_datetime_utc:new Date(Date.now()+86400000).toISOString(),estimated_capacity_impact_pct:0,patients_at_risk:0,related_shipment_id:null,response_action:'Review required',synthetic_record:true,scenario_id:null}
    try{
      if(dbStatus==='connected'){const r=await fetch(`${API_BASE}/api/data/resilience_alerts`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(a)});if(!r.ok)throw Error((await r.json()).error||'Insert failed');refreshDatabase()}
      else persist({...data,alerts:[{id:a.alert_id,title:a.title,facility:a.affected_city,severity:a.severity,status:a.alert_status,type:a.alert_type},...data.alerts]})
      setModal(null);notify('Alert created'+(dbStatus==='connected'?' in PostgreSQL':' in local demo'))
    }catch(e){notify('Could not create alert: '+e.message)}
  }
  function exportCsv(rows,name){
    const keys=Object.keys(rows[0]||{})
    const csv=[keys.join(','),...rows.map(r=>keys.map(k=>'"'+String(r[k]??'').replaceAll('"','""')+'"').join(','))].join('\n')
    const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([csv],{type:'text/csv'}));a.download=name+'.csv';a.click();URL.revokeObjectURL(a.href)
  }
  /* Motion plumbing: pointer spotlight on .spot elements, scroll reveal for .reveal elements. */
  useEffect(()=>{
    const move=e=>{
      const el=e.target.closest?.('.spot');if(!el)return
      const r=el.getBoundingClientRect()
      el.style.setProperty('--mx',(e.clientX-r.left)+'px')
      el.style.setProperty('--my',(e.clientY-r.top)+'px')
    }
    document.addEventListener('pointermove',move,{passive:true})
    return()=>document.removeEventListener('pointermove',move)
  },[])
  useEffect(()=>{
    const els=[...document.querySelectorAll('.reveal:not(.in)')]
    if(!('IntersectionObserver' in window)){els.forEach(e=>e.classList.add('in'));return}
    const io=new IntersectionObserver(es=>es.forEach(e=>{if(e.isIntersecting){e.target.classList.add('in');io.unobserve(e.target)}}),{threshold:.08,rootMargin:'0px 0px -6% 0px'})
    els.forEach(e=>io.observe(e))
    return()=>io.disconnect()
  },[tab,user,data.alerts.length])
  useEffect(()=>{
    const esc=e=>{if(e.key==='Escape'){setSelected(null);setModal(null)}}
    window.addEventListener('keydown',esc);return()=>window.removeEventListener('keydown',esc)
  },[])

  const rows=tab==='patients'?data.patients:tab==='logistics'?data.shipments:tab==='ops'?data.devices:tab==='staff'?data.nurses:tab==='resilience'?data.alerts:[]
  const nurseAssignments=data.operations.nurseAssignments.filter(a=>a.nurse_id===activeNurseId&&a.active_status===true)
  const assignedPatientIds=new Set(nurseAssignments.map(a=>a.patient_id))
  const assignedNursePatients=data.patients.filter(p=>assignedPatientIds.has(p.id))
  const nurseSessions=data.operations.therapySessions.filter(s=>assignedPatientIds.has(s.patient_id))
  const activePatientAssignments=data.operations.nurseAssignments.filter(a=>a.active_status===true)
  const patientCareTeam=patientId=>activePatientAssignments.filter(a=>a.patient_id===patientId).map(a=>({...a,nurse:data.nurses.find(n=>n.id===a.nurse_id)})).filter(a=>a.nurse)
  const patientTherapyCount=patientId=>data.operations.therapySessions.filter(s=>s.patient_id===patientId).length
  const patientTherapyEpisodeCount=patientId=>data.operations.therapyEpisodes.filter(s=>s.patient_id===patientId).length
  const patientOpenInterventionCount=patientId=>data.operations.interventions.filter(x=>x.patient_id===patientId&&!/completed|closed|resolved/i.test(x.status||'')).length
  const nurseAlerts=data.operations.riskRegister.filter(r=>r.severity==='Critical'||r.severity==='High').map(r=>({...r,id:r.risk_id,title:r.risk_type,severity:r.severity,facility:(data.hospitals||workbook.hospitals).find(h=>h.hospital_id===r.hospital_id)?.hospital_name||r.hospital_id,type:'Patient risk',status:r.status,patient:data.patients.find(p=>p.id===r.patient_id)?.name||r.patient_id}))
  const activeNurseInterventions=data.operations.interventions.filter(x=>x.assigned_nurse_id===activeNurseId&&!/completed|closed|resolved/i.test(x.status||''))
  const activeNurseName=user?.role==='Nurse'?user.name:(data.nurses.find(n=>n.id===activeNurseId)?.name||'Assigned Nurse')
  const incomingLeaveRequests=leaveRequests.filter(x=>x.cover_nurse_id===activeNurseId)
  const outgoingLeaveRequests=leaveRequests.filter(x=>x.requesting_nurse_id===activeNurseId)
  const leaveDays=leaveStart&&leaveEnd&&new Date(leaveEnd)>=new Date(leaveStart)?Math.floor((new Date(leaveEnd+'T00:00:00')-new Date(leaveStart+'T00:00:00'))/86400000)+1:0
  const coverNurse=data.nurses.find(n=>n.id===coverNurseId)
  const coverPatientCount=new Set(data.operations.nurseAssignments.filter(a=>a.nurse_id===coverNurseId&&a.active_status===true).map(a=>a.patient_id)).size
  const coverPatientIds=new Set(data.operations.nurseAssignments.filter(a=>a.nurse_id===coverNurseId&&a.active_status===true).map(a=>a.patient_id))
  const coverSessionCount=data.operations.therapySessions.filter(x=>coverPatientIds.has(x.patient_id)).length
  const stockExceptions=data.operations.inventory.filter(x=>Number(x.available_qty??x.on_hand_qty??0)<=Number(x.reorder_threshold??0))
  const visible=useMemo(()=>rows.filter(r=>Object.values(r).join(' ').toLowerCase().includes(query.toLowerCase())).filter(r=>filter==='All'||r.risk===filter||r.status===filter||r.severity===filter),[rows,query,filter])
  const activeAlerts=data.alerts.filter(a=>a.status==='Active').length
  const highRisk=data.patients.filter(p=>['High','Critical'].includes(p.risk)).length
  const criticalPatients=data.patients.filter(p=>String(p.risk).trim().toLowerCase()==='critical').length
  const highAcuityPatients=data.patients.filter(p=>String(p.risk).trim().toLowerCase()==='high').length
  const icuBedsOccupied=(data.hospitals||[]).reduce((sum,h)=>sum+(Number(h.icu_occupied_beds)||0),0)
  const delayed=data.shipments.filter(s=>s.status==='Delayed').length
  const share=(v,t)=>t?Math.min(100,Math.round(v/t*100)):0
  const kpis=[
    ['Active patients',data.patients.length,Users,'blue',100],
    ['High-risk patients',highRisk,HeartPulse,'red',share(highRisk,data.patients.length)],
    ['Delayed shipments',delayed,Truck,'amber',share(delayed,data.shipments.length)],
    ['Active alerts',activeAlerts,AlertTriangle,'purple',share(activeAlerts,data.alerts.length)]
  ]
  const telemetry=[
    ['FACILITIES',(data.hospitals||workbook.hospitals).length,'Network nodes',Building2,false],
    ['ACTIVE CENSUS',data.patients.length,'Patient records',UserRound,false],
    ['CRITICAL ALERTS',data.alerts.filter(a=>a.severity==='Critical'||a.severity==='High').length,'Requires review',AlertTriangle,true],
    ['FIELD NURSES',data.nurses.length,'Care workforce',Stethoscope,false],
    ['PENDING THERAPIES',data.patients.filter(p=>/active|ongoing/i.test(p.status)).length,'Active care records',Syringe,false],
    ['DELAYED SHIPMENTS',data.shipments.filter(s=>/delay/i.test(s.status)).length,'Supply exceptions',Truck,true],
    ['DEVICE ATTENTION',data.devices.filter(d=>/fault|alarm|maintenance|critical/i.test(String(d.status))).length,'Service review',Cpu,false],
    ['RESILIENCE ALERT',activeAlerts,'Active events',ShieldAlert,true]
  ]

  // Route-level returns stay below every hook so each render calls the same hooks,
  // even when a session ends while the bedside device page is open.
  if(window.location.pathname==='/patient'||(window.location.pathname==='/iot-device'&&user))return <IoTDevicePage/>
  if(!user)return <>
    <Background/>
    <Login onEnter={async(email,password)=>{try{const response=await fetch(`${API_BASE}/api/auth/login`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({login:email,password})});const result=await response.json();if(!response.ok)throw Error(result.detail||'Employee ID/email or password is incorrect.');accessTokenMemory=result.access_token;localStorage.setItem('cc-token',result.access_token);const u=result.user;if(u.role==='Nurse')setData(prev=>restrictNurseView({...prev,operations:{...prev.operations}},u.nurseId));setUser(u);localStorage.setItem('cc-user',JSON.stringify(u));const firstTab=allowedTabs(u.role)[0];if(firstTab)setTab(firstTab);return ''}catch(error){return error.message||'Sign in failed.'}}}/>
  </>

  if(window.location.pathname==='/iot-device')return <IoTDevicePage/>

  const heads=tab==='patients'?['Patient','Facility','Risk','Care pathway','Assigned nurse','Status']:tab==='logistics'?['Shipment','Origin','Destination','Supply','Quantity','Status','ETA']:tab==='ops'?['Device','Facility','Unit','Health score','Status','Ticket','Technician']:tab==='staff'?['Nurse','Facility','Specialty','Workload','Status']:['Alert','Facility','Type','Severity','Status']
  const cells=r=>tab==='patients'?[<><b>{r.name}</b><small>{r.id} · {r.age} years</small></>,r.facility,<span className={'tag '+(r.risk==='Critical'?'red':r.risk==='High'?'amber':'green')}>{r.risk}</span>,r.care,r.nurse,r.status]
    :tab==='logistics'?[<b>{r.id}</b>,r.origin,r.destination,r.item,r.quantity,<span className={'tag '+(r.status==='Delayed'?'red':'green')}>{r.status}</span>,r.eta]
    :tab==='ops'?[<><b>{r.name}</b><small>{r.id}</small></>,r.facility,r.unit,<span className="health"><i style={{'--w':Math.max(0,Math.min(100,Number(r.health)||0))+'%'}}/>{r.health}%</span>,<span className="tag">{r.status}</span>,r.ticket,r.technician]
    :tab==='staff'?[<><b>{r.name}</b><small>{r.id}</small></>,r.facility,r.specialty,<span className="health"><i style={{'--w':Math.min(100,share(Number(r.load)||0,Number(r.capacity)||0))+'%'}}/>{r.load}/{r.capacity}</span>,<span className="tag">{r.status}</span>]
    :[<><b>{r.title}</b><small>{r.id}</small></>,r.facility,r.type,<span className={'tag '+(r.severity==='Critical'?'red':'amber')}>{r.severity}</span>,r.status]

  return <div className="shell" data-tab={tab} data-role={user.role}>
    <Background/>

    <aside className="sidebar" style={{'--idx':navIndex,'--n':navModules.length}}>
      <div className="brand"><figure className="brand-plate"><BrandLogo className="company-logo"/></figure><div className="brand-divider"/><div><b>Care Compass</b><small>HEALTHCARE COMMAND CENTER</small></div></div>
      <div className="side-label">WORKSPACE</div>
      <div className="nav-list">
        <i className="nav-pill"/>
        {navModules.map(([id,label,Icon])=><button key={id} className={'nav '+(tab===id?'active':'')} onClick={()=>go(id)}><Icon size={18}/>{label}<span>{id==='resilience'&&activeAlerts?<em className="count-badge">{activeAlerts}</em>:''}</span></button>)}
      </div>
      <div className="sidebar-bottom">
        <div className="user-chip"><div className="avatar">{initials(user.name)}</div><div><b>{user.name}</b><small>{user.role}</small></div></div>
        <button className="nav signout" onClick={signOut}><LogOut size={17}/> Sign out</button>
      </div>
    </aside>

    <main className="main">
      <header className="topbar">
        <div className="crumb"><span>Care Compass</span><ChevronRight size={14}/><b>{current[1]}</b></div>
        <div className="top-actions">
          {onBack&&<button onClick={onBack} style={{color:"inherit",fontWeight:700,textDecoration:"underline",whiteSpace:"nowrap"}}>Back to Care Compass</button>}<DisplayModeToggle />
          <span className={'live '+(dbStatus==='connected'?'is-connected':dbStatus==='offline'?'is-offline':'')} title={dbError||'PostgreSQL connection status'}><i/> {dbStatus==='connected'?'POSTGRES LIVE':dbStatus==='connecting'?'CONNECTING TO POSTGRES':'POSTGRES OFFLINE'}</span>
          <button className="icon-button" aria-label="Weather journey portal" title="Weather journey portal" onClick={()=>{if(user?.role==="Nurse"){setTab("staff")}else if(user?.role==="Logistics Manager"){const shipment=data.shipments?.[0];if(shipment)setSelected({type:"logistics",record:shipment})}setJourneyRetry(x=>x+1);setWeatherPortalOpen(true)}}><CloudLightning size={18}/></button><button className="icon-button" aria-label="Operations Copilot" onClick={()=>window.dispatchEvent(new Event('carecompass-open-nursing-copilot'))}><Brain size={18}/></button>
          <button className="icon-button" aria-label="Alerts" onClick={()=>notify(activeAlerts+' active alerts')}><Bell size={18}/>{activeAlerts>0&&<em className="dot-badge"/>}</button>
          <button className="icon-button only-compact" aria-label="Sign out" onClick={signOut}><LogOut size={17}/></button>
          <div className="avatar small">{initials(user.name)}</div>
        </div>
      </header>

      <div className={tab==='twin'?'content command-center':'content'} key={tab}>
        <div className="page-heading rise" style={{'--i':0}}>
          <div>
            <div className="eyebrow">NETWORK OPERATIONS / {current[1].toUpperCase()}</div>
            <h1>{tab==='twin'?<>Good morning, <span className="grad-text">{user.name.split(' ')[0]}</span></>:current[1]}</h1>
            <p>{tab==='twin'?'Here is the current operational picture across your connected care network.':descriptions[tab]}</p>
            {tab==='twin'&&<EcgLine className="hero-ecg"/>}
          </div>
          <div className="heading-actions">
            <span className="date-pill"><Clock size={15}/> {new Date().toLocaleDateString('en-IN',{weekday:'short',day:'2-digit',month:'short',year:'numeric'})}</span>
            <button className="secondary" onClick={()=>exportCsv(rows.length?rows:data.audit,tab+'-export')}><Download size={15}/> Export</button>
          </div>
        </div>


        {tab==='automation'?<section className="workflow-page automation-page">
          <div className="workflow-banner automation-banner"><div><span className="eyebrow">CARE COMPASS · AUTOMATIC MONITORING</span><h2>Issues are checked for you</h2><p>Care Compass checks upcoming home visits, shipment delays, delivery-area weather and low stock. You review the findings and decide what action to take.</p></div><div className="automation-live"><i/>{automationStatus?.enabled?'MONITORING ENABLED':'CONNECTING'}</div></div>
          {automationError&&<div className="data-notice db-warning"><b>Could not load automatic checks</b><span>{automationError}</span><button className="text-button" onClick={()=>setRefreshKey(v=>v+1)}>Try again</button></div>}
          <div className="automation-toolbar"><div><b>Automatic checks</b><span>Runs about every {automationStatus?.schedule_minutes||15} minutes. This page refreshes every minute while open.</span></div><button className="primary" onClick={refreshAutomation} disabled={automationBusy||automationLoading}><RefreshCw size={15} className={automationBusy?'spin':''}/>{automationBusy?'Checking…':'Check now'}</button></div>
          <div className="workflow-kpis automation-kpis">
            <div><small>ALL ITEMS FOUND</small><strong>{automationEvents.length}</strong></div>
            <div><small>NEEDS ATTENTION</small><strong>{automationEvents.filter(x=>x.event_status==='Open').length}</strong></div>
            <div><small>NURSE VISITS</small><strong>{automationEvents.filter(x=>x.module==='Nurse').length}</strong></div>
            <div><small>LOGISTICS & STOCK</small><strong>{automationEvents.filter(x=>x.module==='Logistics').length}</strong></div>
          </div>
          <div className="panel automation-explainer"><div className="automation-explainer-icon"><ClipboardCheck size={20}/></div><div><b>What happens automatically?</b><p>Potential issues are collected here. No shipment is rerouted, no visit is cancelled and no stock is ordered automatically. A person reviews and approves the next step.</p></div></div>
          <div className="panel automation-list-panel"><div className="panel-head"><div><h2><AlertTriangle/> Items to review</h2><p>{automationEvents.length} item{automationEvents.length===1?'':'s'} currently visible for your role</p></div><span className="tag amber">{automationEvents.filter(x=>x.event_status==='Open').length} OPEN</span></div>
            {automationLoading&&!automationEvents.length?<p className="empty">Loading automatic check results…</p>:automationEvents.length?automationEvents.map(event=><article className={'automation-event '+(event.event_status==='Acknowledged'?'reviewed':'')} key={event.event_id}>
              <div className={'automation-event-mark '+String(event.severity||'').toLowerCase()}><AlertTriangle size={17}/></div>
              <div className="automation-event-copy"><div className="automation-event-meta"><span className={'tag '+(event.severity==='High'?'red':event.severity==='Moderate'?'amber':'green')}>{event.severity||'Review'}</span><span>{event.module==='Nurse'?'NURSE VISIT':'LOGISTICS'}</span><span>{event.entity_id}</span></div><h3>{event.title}</h3><p>{event.description}</p><div className="automation-next-step"><b>Suggested next step</b><span>{event.recommended_action}</span></div><small>Last noticed: {event.last_seen_utc?new Date(event.last_seen_utc).toLocaleString():'Not available'}{event.acknowledged_by?' · Reviewed by '+event.acknowledged_by:''}</small></div>
              <div className="automation-event-action">{event.event_status==='Acknowledged'?<span className="automation-reviewed"><CheckCircle2 size={15}/> Reviewed</span>:<button className="secondary" onClick={()=>acknowledgeAutomation(event)}>Mark reviewed</button>}</div>
            </article>):<p className="empty">No items have been raised by the automatic checks. Select “Check now” to run a fresh check.</p>}
          </div>
          <p className="automation-footnote">Weather information is advisory and may use an approximate hospital location when a patient's location is unavailable. Always confirm local conditions and clinical urgency before changing a visit or delivery plan.</p>
        </section>:user.role==='Head Nurse'&&tab==='headnurse'?<section className="workflow-page head-nurse-page">
          <div className="workflow-banner"><div><span className="eyebrow">CLINICAL OPERATIONS · HEAD NURSE WORKSPACE</span><h2>Emily Carter · Head Nurse Command Center</h2><p>Oversee nursing capacity, patient assignments, high-risk cases and shift readiness across the care network.</p></div><span className="tag teal">EMPLOYEE ID · NUR0001</span></div>
          <div className="data-notice"><b>Welcome, Emily Carter</b><span>Head Nurse · Workforce oversight and clinical coordination · {dbStatus==='connected'?'Live PostgreSQL data':'Demo preview data'}</span><button className="text-button" onClick={refreshDatabase}>Refresh data</button></div>
          <div className="workflow-kpis clinical-kpis">
            <div className="clinical-kpi staff"><small>NURSING STAFF</small><strong>{data.nurses.length}</strong></div>
            <div className="clinical-kpi workforce"><small>ACTIVE NURSES</small><strong>{data.nurses.filter(n=>/active|on duty/i.test(n.status||'')).length}</strong></div>
            <div className="clinical-kpi assignments"><small>ACTIVE PATIENT ASSIGNMENTS</small><strong>{activePatientAssignments.length}</strong></div>
            <div className="clinical-kpi critical"><small>CRITICAL ACUITY</small><strong>{criticalPatients}</strong><span>Source-labelled Critical only</span></div>
            <div className="clinical-kpi high"><small>HIGH ACUITY</small><strong>{highAcuityPatients}</strong><span>Kept separate from Critical</span></div>
            <div className="clinical-kpi icu"><small>ICU BEDS OCCUPIED</small><strong>{icuBedsOccupied.toLocaleString()}</strong><span>Facility-reported bed total, not patient-level ICU census</span></div>
          </div>
          {criticalPatients>50&&<div className="clinical-data-warning" role="status"><strong>Clinical classification review required</strong><span>{criticalPatients} patient records are labelled Critical in the source. The application is showing the source count without changing patient acuity; validate these records with clinical governance before any reclassification.</span></div>}
          <div className="head-nurse-grid">
            <div className="panel"><div className="panel-head"><div><h2><Stethoscope/> Nursing workforce</h2><p>Review each nurse’s current patient load, capacity and availability.</p></div><select value={headNurseFilter} onChange={e=>setHeadNurseFilter(e.target.value)}><option>All</option><option>Active</option><option>On Leave</option><option>Inactive</option></select></div>
              <div className="head-nurse-search"><input value={query} onChange={e=>setQuery(e.target.value)} placeholder="Search nurse name, ID, specialty or facility…"/></div>
              {data.nurses.filter(n=>(headNurseFilter==='All'||(headNurseFilter==='Active'?/active|on duty/i.test(n.status||''):headNurseFilter==='On Leave'?/leave/i.test(n.status||''):/inactive|terminated/i.test(n.status||'')))&&[n.name,n.id,n.specialty,n.facility].join(' ').toLowerCase().includes(query.toLowerCase())).slice(0,35).map(n=>{const assigned=data.operations.nurseAssignments.filter(a=>a.nurse_id===n.id&&a.active_status===true).length;const pct=share(Number(n.load)||assigned,Number(n.capacity)||0);return <div className="workflow-alert head-nurse-staff-row" key={n.id}><div className="avatar">{initials(n.name)}</div><div className="grow"><b>{n.name}</b><small>{n.id} · {n.specialty||'General'} · {n.facility}</small><div className="head-nurse-load"><i style={{width:pct+'%'}}/></div><small>{assigned||n.load||0} assigned patients · Capacity {n.capacity||'—'}</small></div><span className={'tag '+(/active|on duty/i.test(n.status||'')?'green':/leave/i.test(n.status||'')?'amber':'red')}>{n.status||'Unknown'}</span><button className="secondary" onClick={()=>changeHeadNurseStatus(n,/active|on duty/i.test(n.status||'')?'On Leave':'Active')}>{/active|on duty/i.test(n.status||'')?'Mark leave':'Mark active'}</button></div>})}
              {!data.nurses.length&&<p className="empty">No nurse records loaded.</p>}
            </div>
            <div className="panel"><div className="panel-head"><div><h2><AlertTriangle/> Clinical oversight</h2><p>High-priority patient risks and unresolved interventions requiring leadership review.</p></div></div>
              {nurseAlerts.slice(0,12).map(a=><div className="workflow-alert" key={a.id}><div className="grow"><b>{a.patient} · {a.title}</b><small>{a.id} · {a.facility} · {a.type}</small></div><span className={'tag '+(a.severity==='Critical'?'red':'amber')}>{a.severity}</span><span className="tag">{a.status||'Open'}</span></div>)}
              {!nurseAlerts.length&&<p className="empty">No high or critical patient risks in the loaded records.</p>}
            </div>
          </div>
          <div className="panel"><div className="panel-head"><div><h2><Users/> Patient assignment overview</h2><p>Active nurse-to-patient assignments, grouped by nurse for workload balancing.</p></div><span className="tag teal">{activePatientAssignments.length} ACTIVE LINKS</span></div>
            {data.nurses.map(n=>{const count=data.operations.nurseAssignments.filter(a=>a.nurse_id===n.id&&a.active_status===true).length;return count>0?<div className="workflow-alert" key={n.id}><div className="grow"><b>{n.name}</b><small>{n.id} · {n.specialty||'General'}</small></div><strong>{count} patients</strong><span className="team-workload">Capacity {n.capacity||'—'}</span></div>:null}).filter(Boolean).slice(0,20)}
          </div>
          <div className="panel"><div className="panel-head"><div><h2><HeartPulse/> All-patient directory</h2><p>Network-wide patient visibility for the Head Nurse, with current acuity and assigned nurse.</p></div><span className="tag teal">{data.patients.length} PATIENTS</span></div>
            {data.patients.slice(0,40).map(p=><div className="workflow-alert" key={p.id}><div className="grow"><b>{p.name}</b><small>{p.id} · {p.facility} · {p.care} · Assigned nurse: {p.nurse}</small></div><span className={'tag '+tagTone(p.risk)}>{p.risk}</span><span className="tag">{p.status}</span></div>)}
            {!data.patients.length&&<p className="empty">No patient records loaded.</p>}
          </div>
        </section>:user.role==='Head Nurse'&&tab==='leave'?<section className="workflow-page nurse-leave-page">
          <div className="workflow-banner"><div><span className="eyebrow">HEAD NURSE · WORKFORCE OVERSIGHT</span><h2>Nursing leave & coverage overview</h2><p>Review every nurse's availability and all submitted leave/coverage requests across the nursing team.</p></div><span className="tag amber">{data.nurses.filter(n=>/leave/i.test(n.status||'')).length} NURSES ON LEAVE</span></div>
          <div className="workflow-kpis"><div><small>TOTAL NURSES</small><strong>{data.nurses.length}</strong></div><div><small>ON LEAVE</small><strong>{data.nurses.filter(n=>/leave/i.test(n.status||'')).length}</strong></div><div><small>ACTIVE / ON DUTY</small><strong>{data.nurses.filter(n=>/active|on duty/i.test(n.status||'')).length}</strong></div><div><small>PENDING COVERAGE REQUESTS</small><strong>{leaveRequests.filter(x=>x.request_status==='Pending Approval').length}</strong></div></div>
          <div className="panel"><div className="panel-head"><div><h2><CalendarDays/> Nurse availability</h2><p>All nursing staff and their current recorded employment/availability status.</p></div></div>
            {data.nurses.filter(n=>/leave/i.test(n.status||'')).map(n=><div className="workflow-alert" key={n.id}><div className="grow"><b>{n.name}</b><small>{n.id} · {n.specialty||'General'} · {n.facility}</small></div><span className="tag amber">{n.status}</span></div>)}
            {!data.nurses.some(n=>/leave/i.test(n.status||''))&&<p className="empty">No nurses are currently marked as on leave in the loaded records.</p>}
          </div>
          <div className="panel"><div className="panel-head"><div><h2><Users/> All leave & coverage requests</h2><p>Requests submitted by nurses and their current approval status.</p></div></div>
            {leaveRequests.slice(0,40).map(x=><div className="leave-request-row" key={x.leave_request_id}><div><b>{data.nurses.find(n=>n.id===x.requesting_nurse_id)?.name||x.requesting_nurse_id} → {data.nurses.find(n=>n.id===x.cover_nurse_id)?.name||x.cover_nurse_id}</b><small>{x.leave_start} to {x.leave_end} · {x.leave_days} days · {x.patients_to_cover} patients · {x.sessions_to_cover} sessions</small></div><span className={'tag '+(x.request_status==='Approved'?'green':x.request_status==='Declined'?'red':'amber')}>{x.request_status}</span>{x.request_status==='Pending Approval'&&<div className="leave-decision-buttons"><button className="primary" onClick={()=>decideLeaveRequest(x,'approved')}>Approve</button><button className="secondary" onClick={()=>decideLeaveRequest(x,'declined')}>Decline</button></div>}</div>)}
            {!leaveRequests.length&&<p className="empty">No leave coverage requests have been submitted.</p>}
          </div>
        </section>:user.role==='Nurse'&&tab==='patients'?<section className="workflow-page">
          <div className="workflow-banner"><div><span className="eyebrow">NURSE SPARK · CARE RESPONSE</span><h2>{activeNurseName} · Assigned care & patient safety</h2><p>Clinical alerts assigned to {activeNurseName} are reviewed here. Acknowledge, respond, attend and resolve each case.</p></div><div className="nurse-banner-actions"><span className="tag red">{nurseAlerts.filter(r=>assignedPatientIds.has(r.patient_id)).length} HIGH-RISK CASES</span></div></div>
          <div className="data-notice"><b>Signed in as {activeNurseName}</b><span>Registered nurse · Emergency / Med-Surg workflow</span></div>
          {dbStatus!=='connected'&&<div className="data-notice db-warning"><b>Central command connection unavailable</b><span>{dbError||'Waiting for FastAPI and PostgreSQL.'} · Check that the configured backend is running and refresh.</span><button className="text-button" onClick={refreshDatabase}>Retry connection</button></div>}
          <div className="panel patient-device-messages"><div className="panel-head"><div><h2><Mic/> Patient Messages</h2><p>One-way messages sent from connected bedside devices. Nurses acknowledge and attend in Care Compass; no replies are sent to the device.</p></div><span className="tag violet">{deviceMessages.filter(m=>m.message_status!=='Acknowledged').length} UNACKNOWLEDGED</span></div>{deviceMessages.filter(m=>assignedPatientIds.has(m.patient_id)).slice(0,20).map(m=><div className="workflow-alert" key={m.message_id}><div className="grow"><b>{data.patients.find(p=>p.id===m.patient_id)?.name||m.patient_id}</b><small>{m.device_id} · {new Date(m.created_at).toLocaleString()}</small><p className="device-message-text">{m.message_text}</p></div><span className={'tag '+(m.message_status==='Acknowledged'?'violet':'red')}>{m.message_status}</span>{m.message_status!=='Acknowledged'&&<button className="primary" onClick={()=>acknowledgeDeviceMessage(m)}>Acknowledge</button>}</div>)}{!deviceMessages.length&&<p className="empty">No bedside messages received.</p>}</div>

          <div className="panel"><div className="panel-head"><div><h2><CloudLightning/> Home-visit weather & travel safety</h2><p>Open-Meteo hourly forecast checked against each scheduled home visit. Recommendations require nurse review.</p></div><span className="tag teal">WEATHER FEED</span></div>{nurseWeather.loading?<p className="empty">Checking recorded home-visit locations…</p>:nurseWeather.visits.map(v=>{const tone=v.risk===null?'amber':v.risk?'red':'green';return <div className="workflow-alert" key={v.session_id}><div className="grow"><b>{v.patient?.name||'Assigned patient'} · {weatherTimeLabel(v.scheduled_datetime_utc)}</b><small>{v.forecast?`${weatherLabel(v.forecast.code)} · ${v.forecast.temp??'—'}°C · Rain ${v.forecast.rain??'—'}% · Wind ${v.forecast.wind??'—'} km/h · Gusts ${v.forecast.gust??'—'} km/h`:'Weather forecast unavailable'} · Visibility {v.forecast?.visibility==null?'—':v.forecast.visibility>=1000?(v.forecast.visibility/1000).toFixed(1)+' km':v.forecast.visibility+' m'}</small><small>{v.location?.label||'No city-level location recorded'} · {v.location?.precision||v.forecastError||'Location unavailable'}</small>{v.risk===true?<small>One or more existing weather review thresholds were reached. Review travel policy and patient urgency.</small>:v.risk===false?<small>No configured weather threshold was exceeded at the scheduled forecast hour.</small>:<small>The visit could not be fully assessed from available weather data.</small>}{v.risk===true&&v.safer&&<small>Forecast-supported lower-risk time: {weatherTimeLabel(v.safer.time)} (rain {v.safer.rain}%, wind {v.safer.wind} km/h)</small>}</div><span className={'tag '+tone}>{v.risk===null?'UNKNOWN':v.risk?'REVIEW VISIT':'FAVORABLE'}</span>{v.risk===true&&<button className="secondary" onClick={()=>setSelected({type:'nurse-session',record:v})}>Review timing</button>}</div>})}{!nurseWeather.loading&&!nurseWeather.visits.length&&<p className="empty">{nurseWeather.error||'No home visits to assess.'}</p>}<p className="empty">Weather is advisory only. It does not automatically cancel a visit or override clinical urgency, local travel restrictions, or agency policy.</p></div>
          <div className="workflow-kpis"><div><small>ASSIGNED PATIENTS</small><strong>{assignedNursePatients.length}</strong></div><div><small>HIGH / CRITICAL RISKS</small><strong>{nurseAlerts.filter(r=>assignedPatientIds.has(r.patient_id)).length}</strong></div><div><small>OPEN INTERVENTIONS</small><strong>{activeNurseInterventions.length}</strong></div></div>
          <div className="panel"><div className="panel-head"><div><h2><AlertTriangle/> Nurse Spark alert queue</h2><p>Risk-register cases linked to this nurse's active patient assignments.</p></div><select value={nurseFilter} onChange={e=>setNurseFilter(e.target.value)}><option>All</option><option>Critical</option><option>High</option></select></div>
            {nurseAlerts.filter(r=>assignedPatientIds.has(r.patient_id)&&!['Closed','Resolved'].includes(r.status)).filter(r=>nurseFilter==='All'||r.severity===nurseFilter).slice(0,15).map(r=><div className="workflow-alert" key={r.id}><div className={'severity '+r.severity.toLowerCase()}/><div className="grow"><b>{r.title} · {r.patient}</b><small>{r.id} · {r.facility} · {r.status}</small></div><span className={'tag '+tagTone(r.severity)}>{r.severity}</span><button className="primary" onClick={()=>setSelected({type:'nurse-risk',record:r})}>Respond</button></div>)}
            {!nurseAlerts.some(r=>assignedPatientIds.has(r.patient_id))&&<p className="empty">No high-priority risk-register cases are linked to this nurse.</p>}
          </div>
          <div className="panel"><div className="urgent-alerts-panel"><div className="urgent-panel-head"><div><span className="urgent-live-dot"/><div><h2>Urgent Patient Alerts</h2><p>Live critical and high-priority patient alerts assigned to your care queue</p></div></div><span className="urgent-count">{nurseAlerts.filter(r=>assignedPatientIds.has(r.patient_id)&&!['Closed','Resolved'].includes(r.status)).length} ACTIVE</span></div>
            {nurseAlerts.filter(r=>assignedPatientIds.has(r.patient_id)&&!['Closed','Resolved'].includes(r.status)).sort((a,b)=>(a.severity==='Critical'?-1:1)-(b.severity==='Critical'?-1:1)).slice(0,30).map(r=><button className={'urgent-alert-row '+(r.severity==='Critical'?'critical':'high')} key={r.id} onClick={()=>{setEmergencyAlert(r);setEmergencyStep(0);setEmergencyNote('')}}><span className="urgent-alert-icon"><AlertTriangle size={18}/></span><span className="urgent-alert-copy"><b>{r.title} · {r.patient}</b><small>{r.id} · {r.facility} · {r.status}</small></span><span className="urgent-severity">{r.severity}</span><span className="urgent-open">Open response →</span></button>)}
            {!nurseAlerts.some(r=>assignedPatientIds.has(r.patient_id)&&!['Closed','Resolved'].includes(r.status))&&<p className="urgent-empty">No active urgent patient alerts. New device alerts will appear here automatically.</p>}
          </div>
          <div className="panel-head"><div><h2><HeartPulse/> My assigned patients</h2><p>Active assignments from nurse_patient_assignment.</p></div><span className="tag green">{assignedNursePatients.length} ASSIGNED</span></div>
            {assignedNursePatients.slice(0,20).map(p=>{const team=patientCareTeam(p.id);return <div className="workflow-alert patient-team-summary" key={p.id}><div className="grow"><b>{p.name}</b><small>{p.id} · {p.facility} · {p.care}</small><small className="patient-team-meta">{team.length} active nurse{team.length===1?"":"s"} on care team · {patientTherapyEpisodeCount(p.id)} therapy episode{patientTherapyEpisodeCount(p.id)===1?"":"s"} · {patientTherapyCount(p.id)} sessions · {patientOpenInterventionCount(p.id)} open interventions</small><small className="patient-team-meta">Care team: {team.map(a=>a.nurse.name).join(", ")||"No active nurse team recorded"}</small></div><span className={'tag '+tagTone(p.risk)}>{p.risk}</span><button className="secondary" onClick={()=>setSelected({type:'patients',record:p})}>Patient profile</button></div>})}
          </div>
          <div className="panel nurse-therapy-panel"><div className="panel-head"><div><h2><Clock/> Therapy attendance & rescheduling</h2><p>Track every assigned patient session as attended, not attended, rescheduled or missed.</p></div><span className="tag green">{nurseSessions.length} SESSIONS</span></div><div className="therapy-status-summary"><span>Attended <b>{nurseSessions.filter(x=>['attended','completed'].includes(String(x.session_status||'').toLowerCase())).length}</b></span><span>Not attended <b>{nurseSessions.filter(x=>/not attended/i.test(x.session_status||"")).length}</b></span><span>Rescheduled <b>{nurseSessions.filter(x=>/rescheduled/i.test(x.session_status||"")).length}</b></span><span>Missed <b>{nurseSessions.filter(x=>/missed/i.test(x.session_status||"")).length}</b></span></div>
            {nurseSessions.slice(0,15).map(s=><div className="workflow-alert" key={s.session_id}><div className="grow"><b>{data.patients.find(p=>p.id===s.patient_id)?.name||s.patient_id} · {new Date(s.scheduled_datetime_utc).toLocaleString()}</b><small>{s.patient_id} · {s.session_id} · {s.delivery_mode}</small></div><span className="tag amber">{s.session_status}</span><button className="secondary" onClick={()=>setSelected({type:'nurse-session',record:s})}>Update visit</button></div>)}
            {!nurseSessions.length&&<p className="empty">No therapy sessions are linked to this nurse's active patient assignments.</p>}
          </div>
          <div className="panel"><div className="panel-head"><div><h2><Stethoscope/> Intervention work queue</h2><p>Acknowledge, start response, attend and complete care interventions.</p></div></div>
            {activeNurseInterventions.slice(0,20).map(x=><div className="workflow-alert" key={x.intervention_id}><div className="grow"><b>{x.intervention_type}</b><small>{x.intervention_id} · {x.patient_id} · Risk {x.risk_level}</small></div><span className="tag amber">{x.status}</span><button className="secondary" onClick={()=>setSelected({type:'nurse-intervention',record:x})}>Open task</button></div>)}
            {!activeNurseInterventions.length&&<p className="empty">No open interventions assigned to this nurse.</p>}
          </div>
        </section>:user.role==='Nurse'&&tab==='staff'?<section className="workflow-page nurse-mobility-page">
          <div className="workflow-banner"><div><span className="eyebrow">NURSE MOBILITY · SHARED CARE TEAMS</span><h2>{activeNurseName} · Patient team directory</h2><p>See every patient assigned to you, every other nurse sharing that patient’s care, and each colleague’s role and workload.</p></div><span className="tag green">{assignedNursePatients.length} PATIENTS IN YOUR CARE</span></div>
          <div className="workflow-kpis"><div><small>YOUR PATIENTS</small><strong>{assignedNursePatients.length}</strong></div><div><small>OTHER NURSES IN YOUR TEAMS</small><strong>{new Set(assignedNursePatients.flatMap(p=>patientCareTeam(p.id).filter(a=>a.nurse_id!==activeNurseId).map(a=>a.nurse_id))).size}</strong></div><div><small>ACTIVE THERAPY SESSIONS</small><strong>{nurseSessions.length}</strong></div></div>
          <div className="panel"><div className="panel-head"><div><h2><Users/> Patient-by-patient nursing teams</h2><p>Each patient is listed separately. Team members are drawn from active nurse_patient_assignment records.</p></div><span className="tag teal">{activePatientAssignments.length} ACTIVE ASSIGNMENTS</span></div>
            {assignedNursePatients.map(p=>{const team=patientCareTeam(p.id);const sessions=data.operations.therapySessions.filter(s=>s.patient_id===p.id);return <article className="patient-team-card" key={p.id}>
              <div className="patient-team-heading"><div><b>{p.name}</b><small>{p.id} · {p.facility} · {p.care}</small></div><div className="patient-team-counts"><span>{team.length} nurses</span><span>{sessions.length} therapy sessions</span></div></div>
              <div className="patient-team-members">{team.map(a=><div className={'patient-team-member '+(a.nurse_id===activeNurseId?'current-nurse':'')} key={a.assignment_id}><div className="avatar">{initials(a.nurse.name)}</div><div className="grow"><b>{a.nurse.name}{a.nurse_id===activeNurseId?' · You':''}</b><small>{a.care_role||'Care team'} · {a.nurse.specialty||'General'} · {a.nurse.source?.shift||'Shift not listed'}</small></div><span className="team-workload">{a.nurse.load??'—'}/{a.nurse.capacity??'—'} patients</span></div>)}</div>
              {!team.length&&<p className="empty">No active nurse assignments are recorded for this patient.</p>}
              <div className="patient-team-footer"><span>Therapy: {sessions.filter(s=>/attended|completed/i.test(s.session_status||'')).length} attended · {sessions.filter(s=>/missed|not attended/i.test(s.session_status||'')).length} missed/not attended · {sessions.filter(s=>/rescheduled/i.test(s.session_status||'')).length} rescheduled</span><button className="secondary" onClick={()=>setSelected({type:'patients',record:p})}>Open patient profile</button></div>
            </article>})}
            {!assignedNursePatients.length&&<p className="empty">No active patient assignments are linked to this nurse.</p>}
          </div>
          <div className="panel"><div className="panel-head"><div><h2><Stethoscope/> Colleagues sharing your patients</h2><p>Distinct nurses who work with at least one patient also assigned to you.</p></div></div>
            {[...new Set(assignedNursePatients.flatMap(p=>patientCareTeam(p.id).filter(a=>a.nurse_id!==activeNurseId).map(a=>a.nurse_id)))].map(id=>{const n=data.nurses.find(x=>x.id===id);const shared=assignedNursePatients.filter(p=>patientCareTeam(p.id).some(a=>a.nurse_id===id));return n?<div className="workflow-alert" key={id}><div className="avatar">{initials(n.name)}</div><div className="grow"><b>{n.name}</b><small>{n.id} · {n.specialty||'General'} · {n.source?.shift||'Shift not listed'} · Shares care for {shared.length} patient{shared.length===1?'':'s'}</small></div><span className="team-workload">{n.load??'—'}/{n.capacity??'—'} patients</span></div>:null})}
          </div>
        </section>:user.role==='Nurse'&&tab==='leave'?<section className="workflow-page nurse-leave-page">
          <div className="workflow-banner"><div><span className="eyebrow">NURSE MOBILITY · LEAVE PLANNING</span><h2>Leave & shift coverage</h2><p>Request time away, nominate a colleague, review the workload being handed over and track approval before coverage is confirmed.</p></div><span className="tag amber">{outgoingLeaveRequests.filter(x=>x.request_status==='Pending Approval').length} REQUESTS AWAITING APPROVAL</span></div>
          <div className="panel nurse-leave-panel">
            <div className="panel-head"><div><h2><Clock/> Leave & shift coverage</h2><p>Request leave and nominate a colleague to cover your patients and therapy sessions. Work is not transferred unless the colleague approves.</p></div><span className="tag amber">{outgoingLeaveRequests.filter(x=>x.request_status==='Pending Approval').length} PENDING</span></div>
            <div className="leave-workload-grid">
              <div><small>YOUR ASSIGNED PATIENTS</small><strong>{assignedNursePatients.length}</strong></div>
              <div><small>YOUR THERAPY SESSIONS</small><strong>{nurseSessions.length}</strong></div>
              <div><small>YOUR OPEN INTERVENTIONS</small><strong>{activeNurseInterventions.length}</strong></div>
            </div>
            <div className="leave-request-form">
              <label>Leave starts<input type="date" value={leaveStart} onChange={e=>setLeaveStart(e.target.value)}/></label>
              <label>Leave ends<input type="date" min={leaveStart||undefined} value={leaveEnd} onChange={e=>setLeaveEnd(e.target.value)}/></label>
              <label>Colleague to request as cover<select value={coverNurseId} onChange={e=>setCoverNurseId(e.target.value)}><option value="">Select covering nurse</option>{data.nurses.filter(n=>n.id!==activeNurseId&&/active|employed/i.test(n.status||'')).map(n=><option key={n.id} value={n.id}>{n.name} · {n.id}</option>)}</select></label>
              <div className="leave-days-preview"><small>LEAVE DURATION</small><strong>{leaveDays} day{leaveDays===1?'':'s'}</strong></div>
            </div>
            {coverNurse&&<div className="cover-load-preview"><b>{coverNurse.name}'s current workload</b><span>{coverPatientCount} active patients · {coverSessionCount} therapy sessions</span><strong>After approval: {coverPatientCount+assignedNursePatients.length} patients · {coverSessionCount+nurseSessions.length} sessions</strong></div>}
            <button className="primary" disabled={leaveBusy||!leaveDays||!coverNurseId} onClick={sendLeaveRequest}>{leaveBusy?'SENDING REQUEST…':'SEND COVERAGE REQUEST FOR APPROVAL'}</button>
            <div className="leave-request-list">
              <h3>Requests sent by you</h3>
              {outgoingLeaveRequests.slice(0,5).map(x=><div className="leave-request-row" key={x.leave_request_id}><div><b>{data.nurses.find(n=>n.id===x.cover_nurse_id)?.name||x.cover_nurse_id}</b><small>{x.leave_start} to {x.leave_end} · {x.leave_days} days · {x.patients_to_cover} patients · {x.sessions_to_cover} sessions</small></div><span className={'tag '+(x.request_status==='Approved'?'green':x.request_status==='Declined'?'red':'amber')}>{x.request_status}</span></div>)}
              {!outgoingLeaveRequests.length&&<p className="empty">No leave coverage requests submitted yet.</p>}
              <h3>Requests awaiting your approval</h3>
              {incomingLeaveRequests.filter(x=>x.request_status==='Pending Approval').map(x=><div className="leave-request-row" key={x.leave_request_id}><div><b>{data.nurses.find(n=>n.id===x.requesting_nurse_id)?.name||x.requesting_nurse_id} needs cover</b><small>{x.leave_start} to {x.leave_end} · {x.leave_days} days · {x.patients_to_cover} patients · {x.sessions_to_cover} sessions</small></div><div className="leave-decision-buttons"><button className="primary" onClick={()=>decideLeaveRequest(x,'approved')}>Accept</button><button className="secondary" onClick={()=>decideLeaveRequest(x,'declined')}>Decline</button></div></div>)}
              {!incomingLeaveRequests.some(x=>x.request_status==='Pending Approval')&&<p className="empty">No coverage approvals waiting for you.</p>}
            </div>
          </div>
        </section>:user.role==='Logistics Manager'&&tab==='logistics'?<section className="workflow-page">
          <div className="workflow-banner"><div><span className="eyebrow">SMART LOGISTICS · SUPPLY CONTINUITY</span><h2>Daniel Brooks · Inventory & shipment operations</h2><p>Identify stock below reorder threshold, choose an operational distribution centre, approve rerouting and confirm delivery.</p></div><span className="tag amber">{stockExceptions.length} STOCK EXCEPTIONS</span></div>
          <div className="workflow-kpis"><div><small>SHIPMENTS</small><strong>{data.shipments.length}</strong></div><div><small>DELAYED / EXCEPTION</small><strong>{data.shipments.filter(s=>/delay|exception/i.test(s.status)).length}</strong></div><div><small>LOW-STOCK ITEMS</small><strong>{stockExceptions.length}</strong></div></div>
          <div className="panel"><div className="panel-head"><div><h2><PackageX/> Inventory exceptions</h2><p>Available quantity compared with configured reorder threshold.</p></div></div>
            {stockExceptions.slice(0,15).map(item=><div className="workflow-alert" key={item.inventory_id}><div className="grow"><b>{item.item_name}</b><small>{item.distribution_center_id} · Available {item.available_qty} · Reorder threshold {item.reorder_threshold}</small></div><span className="tag red">REPLENISH</span></div>)}
            {!stockExceptions.length&&<p className="empty">No inventory rows are currently below reorder threshold.</p>}
          </div>
          <div className="panel"><div className="panel-head"><div><h2><Truck/> Shipment control tower</h2><p>Manage status, route assignment and delivery events.</p></div><select value={logisticsStage} onChange={e=>setLogisticsStage(e.target.value)}><option>All</option>{[...new Set(data.shipments.map(s=>s.status))].map(s=><option key={s}>{s}</option>)}</select></div>
            {data.shipments.filter(s=>logisticsStage==='All'||s.status===logisticsStage).slice(0,25).map(s=><div className="workflow-alert" key={s.id}><div className="grow"><b>{s.id} · {s.item}</b><small>{s.origin} → {s.destination} · Qty {s.quantity} · ETA {s.eta} · {s.priority||'Priority not set'} · {s.tracking||'No tracking number'}</small></div><span className={'tag '+tagTone(s.status)}>{s.status}</span><button className="secondary" onClick={()=>setSelected({type:'logistics',record:s})}>Manage</button></div>)}
          </div>
        </section>:null}

        {tab==='twin'?<>
          <div className="data-notice rise" style={{'--i':1}}><b>{dbStatus==='connected'?'PostgreSQL connected':'Database '+dbStatus}</b><span>{dbStatus==='connected'?'Live records loaded from all operational tables.':dbStatus==='connecting'?'Connecting to Care Compass API…':`Local preview mode. ${dbError} Start the API and refresh.`} Coordinates are approximate and not for navigation.</span><button className="text-button" onClick={refreshDatabase}>Refresh</button></div>

          <div className="kpi-grid">
            {kpis.map(([label,value,Icon,tone,pct],i)=><div key={label} className={'kpi-card spot rise '+tone} style={{'--i':i+2,'--pct':pct+'%'}}>
              <div className={'kpi-icon '+tone}><Icon size={19}/></div>
              <span>{label}</span>
              <strong><CountUp value={value}/></strong>
              <small>dbStatus==='connected'?'Live PostgreSQL records':'Based on local preview records'</small>
              <i className="kpi-bar"><b/></i>
            </div>)}
          </div>

          <section className="telemetry-section reveal">
            <div className="section-title"><h2>Network Telemetry (Unified)</h2><span className="tag green">{(data.hospitals||workbook.hospitals).length} CORE NODES</span></div>
            <div className="telemetry-grid">
              {telemetry.map(([label,value,sub,Icon,danger],i)=><div key={label} className="telemetry-card spot rise" style={{'--i':i}}>
                <div>{label}<span><Icon size={15}/></span></div>
                <strong className={danger?'danger-text':''}><CountUp value={value}/></strong>
                <small>{sub}</small>
              </div>)}
            </div>
          </section>

          <section className="scenario-panel reveal">
            <div className="section-title"><h2>Operational Scenarios (6 Primaries)</h2><span className="eyebrow">ACTION CENTER</span></div>
            {scenarios.map(([title,sub,tag,target,Icon,tone],i)=><div key={title} className={'scenario-row spot rise t-'+tone} style={{'--i':i}} onClick={()=>go(target)}>
              <div className="scenario-icon"><Icon size={18}/></div>
              <div className="scenario-copy"><b>Scenario {i+1}: {title}</b><small>{sub}</small></div>
              <span className="scenario-tag">{tag}</span>
              <button className="scenario-action" onClick={e=>{e.stopPropagation();go(target)}}>Review <ChevronRight size={13}/></button>
            </div>)}
          </section>

          <section className="panel reveal" style={{marginTop:20}}>
            <div className="panel-head"><div><h2><Activity/> Golden Scenario Runner</h2><p>Execute and verify the five documented workflows against PostgreSQL records and linked history.</p></div><span className="tag green">SCN1–SCN5</span></div>
            <div className="scenario-runner">
              {[
                ['SCN1','Storm Disruption','Supply plan → allocation → alternate distribution centre → reroute → delivery'],
                ['SCN2','Missed Therapy','Missed session → deactivate old nurse → replacement assignment → completed intervention'],
                ['SCN3','Device Failure','Device alarm → service ticket → technician → closed work order'],
                ['SCN4','Device Recall','Recall → patient assignment → critical risk → intervention → closed work order'],
                ['SCN5','Firmware Update Campaign','20 device executions → 20 individual audit entries']
              ].map(([id,name,flow])=><div key={id} className="scenario-row">
                <div className="scenario-copy"><b>{id}: {name}</b><small>{flow}</small>
                {scenarioResults[id]&&<><small className={scenarioResults[id].status==='error'?'danger-text':'tag green'}>{scenarioResults[id].status==='error'?scenarioResults[id].message:`${scenarioResults[id].checks?.filter(c=>c.ok).length||0} checks passed`}</small>{scenarioResults[id].checks?.map((c,ix)=><small key={ix} className={c.ok?'scenario-check-ok':'danger-text'}>{c.ok?'✓':'✕'} {c.step}</small>)}{scenarioResults[id].warnings?.map((w,ix)=><small key={'w'+ix} className="scenario-warning">⚠ {w}</small>)}</>}</div>
                <button className="primary" disabled={scenarioBusy!==''||dbStatus!=='connected'||!canExecuteScenario(accessPolicy,user?.role,id)} title={canExecuteScenario(accessPolicy,user?.role,id)?undefined:'Your role cannot run this scenario'} onClick={()=>runScenario(id)}>{scenarioBusy===id?'Running…':scenarioResults[id]?.status==='completed'?'Verify again':'Run & verify'}</button>
              </div>)}
            </div>
          </section>

          <section className="facility-panel reveal">
            <div className="section-title"><h2>Facility Operations Status</h2><span className="eyebrow">{(data.hospitals||workbook.hospitals).length} FACILITIES</span></div>
            <div className="facility-grid">
              {(data.hospitals||workbook.hospitals).slice(0,4).map((h,i)=>{
                const occ=Number(h.occupancy_rate||0)
                const bar=occ>=.9?'red-bar':occ>=.8?'amber-bar':'green-bar'
                return <div key={h.hospital_id} className="facility-row spot rise" style={{'--i':i,'--occ':Math.round(occ*100)+'%'}}>
                  <i className={bar}/>
                  <div><b>{h.hospital_name}</b><small>{h.city||''}{h.state?', '+h.state:''} · {h.hospital_type||'Care facility'}</small><u className={'occ-track '+bar}><s/></u></div>
                  <span>{Math.round(occ*100)}% OCC</span>
                </div>
              })}
            </div>
          </section>

          <div className="grid-main">
            <section className="panel map-panel reveal">
              <div className="panel-head"><div><h2><MapPin/> GIS Vector Twin · recorded positions</h2><p>Facilities, shipments, nurses and active resilience events</p></div><span className="tag green">GIS LAYER</span></div>
              <NetworkMap hospitals={data.hospitals||workbook.hospitals}/>
            </section>
            <section className="panel reveal">
              <div className="panel-head"><div><h2><AlertTriangle/> Attention queue</h2><p>Items requiring operational review</p></div><span className="tag red">{activeAlerts} ACTIVE</span></div>
              {data.alerts.slice(0,4).map((a,i)=><div key={a.id} className="alert-row" style={{'--i':i}}><div className={'severity '+a.severity.toLowerCase()}/><div className="grow"><b>{a.title}</b><small>{a.facility} · {a.type}</small></div><span className={'tag '+tagTone(a.severity)}>{a.severity}</span></div>)}
            </section>
          </div>

          <section className="panel reveal">
            <div className="panel-head"><div><h2><Command/> Operational activity</h2><p>Recent auditable actions across modules</p></div><button className="text-button" onClick={()=>go('resilience')}>View alerts <ArrowUpRight size={15}/></button></div>
            {data.audit.slice(0,5).map((a,i)=><div key={a.id+'-'+i} className="audit-row" style={{'--i':i}}><CheckCircle2 size={16}/><div><b>{a.action}</b><small>{a.entity} · {a.actor}</small></div><time>{new Date(a.at).toLocaleTimeString()}</time></div>)}
          </section>
        </>:<>
          <div className="toolbar rise" style={{'--i':1}}>
            <div className="search"><Search size={17}/><input placeholder={'Search '+current[1].toLowerCase()+'...'} value={query} onChange={e=>setQuery(e.target.value)}/></div>
            <select value={filter} onChange={e=>setFilter(e.target.value)}><option>All</option>{[...new Set(rows.flatMap(r=>[r.status,r.risk,r.severity]).filter(Boolean))].map(x=><option key={x}>{x}</option>)}</select>
            {tab==='resilience'&&<button className="primary shine" onClick={()=>setModal({kind:'alert'})}><Plus size={16}/> Create alert</button>}
          </div>
          <div className="table-panel rise" style={{'--i':2}}>
            <div className="table-title"><div><h2>{current[1]} register</h2><p>{visible.length} records · searchable synthetic operational data</p></div><button className="secondary" onClick={()=>exportCsv(visible,tab+'-records')}><Download size={15}/> CSV</button></div>
            <div className="table-scroll">
              <table>
                <thead><tr>{heads.map(h=><th key={h}>{h}</th>)}<th>Action</th></tr></thead>
                <tbody>{visible.map((r,ri)=><tr key={r.id} style={{'--i':ri}}>{cells(r).map((v,ci)=><td key={ci}>{v}</td>)}<td><button className="row-action" onClick={()=>setSelected({type:tab,record:r})}>Open <ChevronRight size={14}/></button></td></tr>)}</tbody>
              </table>
              {!visible.length&&<div className="empty">No records match your search.</div>}
            </div>
          </div>

        </>}

      {weatherPortalOpen&&<div className="urgent-drawer-scrim weather-journey-scrim" style={{zIndex:1200}} onClick={()=>setWeatherPortalOpen(false)}>
        <section className="panel weather-journey-modal" role="dialog" aria-modal="true" aria-label="Weather journey forecast" onClick={e=>e.stopPropagation()}>
          <div className="panel-head weather-journey-title"><div><div className="eyebrow">CARE COMPASS / WEATHER JOURNEY PORTAL</div><h1><CloudLightning size={26}/> Weather journey briefing</h1><p>Interactive route, forecast conditions and human-reviewed travel guidance.</p></div><button className="icon-button" aria-label="Close weather portal" onClick={()=>setWeatherPortalOpen(false)}><X/></button></div>
          {['Nurse','Head Nurse'].includes(user?.role)?<>
            <div className="workflow-kpis journey-steps"><div><small>STEP 1 · {user.role==='Nurse'?'YOUR':'TEAM'} HOME VISITS</small><strong>{nurseWeather.visits.length} visits assessed</strong></div><div><small>STEP 2 · WEATHER CHECK</small><strong>{nurseWeather.loading?'Updating forecast…':nurseWeather.visits.filter(v=>v.risk===true).length+' visits need review'}</strong></div><div><small>STEP 3 · ACTION</small><strong>{user.role==='Nurse'?'Nurse review required':'Assigned nurse review required'}</strong></div></div>
            {nurseWeather.loading?<section className="journey-fallback-panel"><div><h2>Loading assigned visit details</h2><p>Displaying recorded facility locations while visit data loads.</p></div><WeatherJourneyMap fallbackHospitals={data.hospitals||[]} onRetry={()=>setJourneyRetry(x=>x+1)}/></section>:nurseWeather.visits.map(v=>{
              const tone=v.risk===null?'amber':v.risk?(v.riskFactors.length>=2||v.forecast?.code>=95?'red':'amber'):'green';
              const status=v.risk===null?'ASSESSMENT INCOMPLETE':v.risk?(tone==='red'?'HIGHER WEATHER RISK':'WEATHER CAUTION'):'FAVORABLE FORECAST';
              const scheduled=new Date(v.scheduled_datetime_utc);
              const locationText=v.location?.label||'No city-level location recorded';
              return <article className="journey-visit-card" key={v.session_id}>
                <div className="journey-visit-heading">
                  <div><span className="journey-eyebrow"><MapPin size={14}/> HOME VISIT · {v.delivery_mode||'Scheduled care'}</span><h2>{v.patient?.name||'Assigned patient'}</h2><p><Clock size={15}/>{Number.isNaN(scheduled.valueOf())?'Visit time not recorded':weatherTimeLabel(v.scheduled_datetime_utc)} <span>·</span> <MapPin size={15}/>{locationText}</p></div>
                  <span className={`journey-status ${tone}`}><i/>{status}</span>
                </div>
                <div className="journey-context-row"><span><b>Visit status</b>{v.session_status||'Scheduled'}</span><span><b>Location precision</b>{v.location?.precision||'Location unavailable'}</span><span><b>Route origin</b>{v.origin?.label||'Not available'}</span></div>
                <div className="journey-main-grid">
                  <section className="journey-map-section" aria-label="Route map">
                    <div className="journey-section-heading"><div><h3><Route size={17}/> Nurse journey map</h3><p>{v.location?.approximate?'Approximate city-level destination; the patient home address is not shown.':v.origin?.precision||'Recorded coordinates only.'}</p></div><span className="journey-map-badge">GIS VIEW</span></div>
                    <WeatherJourneyMap visit={v} fallbackHospitals={data.hospitals||[]} onRetry={()=>setJourneyRetry(x=>x+1)}/>
                    {!v.location?.coordinates&&<p className="journey-data-note">{v.locationError||'The recorded city could not be resolved. The map retains available facility references and does not place an invented patient marker.'}</p>}
                    <div className="journey-route-stats"><div><small>ROAD DISTANCE</small><b>{v.route?`${v.route.distanceKm.toFixed(1)} km`:'Unavailable'}</b></div><div><small>TRAVEL ESTIMATE</small><b>{v.route?`${Math.round(v.route.minutes)} min`:'Unavailable'}</b></div><div><small>ROUTE BASIS</small><b>{v.route?(v.location?.approximate?'City-level estimate':v.origin?.sourceType==='assigned_facility'?'Facility-origin estimate':'Driving route estimate'):v.routeError||'Coordinates needed'}</b></div></div>
                    {(v.routeError||v.locationError||v.forecastError)&&<div className="journey-retry-row" role="status"><span>{v.routeError||v.locationError||v.forecastError}</span><button type="button" onClick={()=>setJourneyRetry(x=>x+1)}>Retry location, route and forecast</button></div>}
                    {v.route?.approximate&&<p className="journey-data-note">{v.origin?.sourceType==='assigned_facility'?'Route starts at the nurse’s assigned facility, not a live nurse position. ':''}{v.location?.approximate?'The destination is a geocoded city reference, not the patient’s exact residence.':'The patient marker uses recorded coordinates.'} Travel distance and time are estimates.</p>}
                  </section>
                  <section className="journey-weather-section" aria-label="Weather forecast">
                    <div className="journey-section-heading"><div><h3><CloudLightning size={17}/> Visit-time forecast</h3><p>{v.forecast?.time?`Forecast valid ${weatherTimeLabel(v.forecast.time)}`:'Forecast data unavailable for this visit time'}</p></div>{v.forecast&&<span className={`journey-weather-icon ${tone}`}><JourneyWeatherIcon code={v.forecast.code} size={25}/></span>}</div>
                    {v.forecast?<>
                      <div className="journey-weather-condition"><div><b>{weatherLabel(v.forecast.code)}</b><small>Open-Meteo hourly estimate</small></div><span className={`journey-status ${tone}`}><i/>{status}</span></div>
                      <div className="journey-metric-grid"><div><Thermometer/><small>Temperature</small><b>{v.forecast.temp==null?'—':`${v.forecast.temp} °C`}</b></div><div><Droplets/><small>Precipitation</small><b>{v.forecast.rain==null?'—':`${v.forecast.rain}%`}</b></div><div><Wind/><small>Wind / gust</small><b>{v.forecast.wind==null?'—':`${v.forecast.wind} / ${v.forecast.gust??'—'} km/h`}</b></div><div><Eye/><small>Visibility</small><b>{v.forecast.visibility==null?'—':v.forecast.visibility>=1000?`${(v.forecast.visibility/1000).toFixed(1)} km`:`${v.forecast.visibility} m`}</b></div></div>
                      {!!v.hourlyForecast.length&&<div className="journey-hourly-block"><div className="journey-subheading"><div><b>Conditions around the visit</b><small>Hourly forecast · precipitation bars and temperature · UTC</small></div><span>{v.hourlyForecast.length} hours</span></div><div className="journey-hourly-chart" role="img" aria-label="Hourly precipitation probability and temperature forecast">{v.hourlyForecast.map((hour,i)=><div className="journey-hour" key={hour.time+i} title={`${weatherTimeLabel(hour.time)}; precipitation ${hour.rain==null?'not available':hour.rain+'%'}; temperature ${hour.temp==null?'not available':hour.temp+' degrees Celsius'}`}><b>{hour.temp==null?'—':`${Math.round(hour.temp)}°`}</b><div className="journey-rain-track"><i style={{height:hour.rain==null?'0%':`${Math.max(5,hour.rain)}%`}}/></div><small>{hour.rain==null?'—':`${hour.rain}%`}</small><span>{new Intl.DateTimeFormat(undefined,{hour:'numeric',timeZone:'UTC'}).format(weatherDate(hour.time))} UTC</span></div>)}</div></div>}
                      {v.routeWeather?.length>0&&<div className="journey-checkpoints"><div className="journey-subheading"><div><b>Weather along route</b><small>Same scheduled hour at available checkpoints</small></div></div><div className="journey-checkpoint-grid">{v.routeWeather.map(point=><div key={point.label}><span>{point.label}</span>{point.weather?<b><JourneyWeatherIcon code={point.weather.observation.code} size={16}/>{point.weather.observation.temp??'—'}° · Rain {point.weather.observation.rain??'—'}%</b>:<b className="journey-missing">Forecast unavailable</b>}</div>)}</div></div>}
                    </>:<p className="journey-forecast-error" role="status">{v.forecastError||'No supported forecast is available for this location and visit time. No weather values are assumed.'}</p>}
                  </section>
                </div>
                <section className={`journey-assessment ${tone}`} aria-label="Weather journey assessment">
                  <div className="journey-assessment-icon">{tone==='green'?<ShieldCheck size={21}/>:<AlertTriangle size={21}/>}</div>
                  <div className="journey-assessment-copy"><span>WEATHER JOURNEY ASSESSMENT</span><h3>{status}</h3><p>{v.risk===null?'Conditions could not be fully assessed from available forecast data.':v.risk?'One or more existing weather review thresholds were reached. Review conditions, travel policy and visit urgency with the appropriate care team.':'No configured weather review threshold was reached at the scheduled forecast hour.'}</p>
                    {v.riskFactors?.length>0?<ul>{v.riskFactors.map((factor,i)=><li key={i}>{factor}</li>)}</ul>:v.risk===false?<p className="journey-no-trigger">No configured rain, wind, gust, visibility or thunderstorm threshold was exceeded.</p>:null}
                    {v.safer&&v.risk===true&&<div className="journey-alternative"><div><b>Forecast-supported lower-risk time</b><small>{weatherTimeLabel(v.safer.time)} · Rain {v.safer.rain}% · Wind {v.safer.wind} km/h</small></div><button className="secondary" onClick={()=>{setSelected({type:'nurse-session',record:v});setWeatherPortalOpen(false)}}>Review timing</button></div>}
                  </div>
                </section>
                <p className="journey-safety-note">Advisory only. This assessment does not determine clinical urgency or automatically cancel or reschedule a visit. Any schedule change continues through the existing nurse review and approval workflow.</p>
              </article>
            })}
            {!nurseWeather.loading&&!nurseWeather.visits.length&&<section className="journey-fallback-panel"><div><span className="journey-eyebrow"><MapPin size={14}/> FACILITY NETWORK REFERENCE</span><h2>No route is available for an upcoming home visit</h2><p>{nurseWeather.error||'There are no assigned home visits to map. This map shows recorded facility locations only; it does not represent a patient route.'}</p><button type="button" className="secondary" onClick={()=>setJourneyRetry(x=>x+1)}>Refresh journey data</button></div><WeatherJourneyMap fallbackHospitals={data.hospitals||[]} onRetry={()=>setJourneyRetry(x=>x+1)}/></section>}
          </>:<>
            <div className="workflow-kpis"><div><small>STEP 1 · SHIPMENT</small><strong>{selected?.type==='logistics'?selected.record.id:'Select a shipment in Logistics Tower'}</strong></div><div><small>STEP 2 · ROUTE</small><strong>{shipmentInsight.route?shipmentInsight.route.km.toFixed(0)+' km':'Route not loaded'}</strong></div><div><small>STEP 3 · WEATHER</small><strong>{shipmentInsight.loading?'Forecast updating':shipmentInsight.routeRisk?'Weather risk detected':'Monitoring conditions'}</strong></div></div>
            <section className="journey-fallback-panel"><div><span className="journey-eyebrow"><MapPin size={14}/> {shipmentInsight.route?'SHIPMENT ROUTE':'GEOGRAPHIC REFERENCE'}</span><h2>{selected?.type==='logistics'?'Route and location map':'Care Compass facility locations'}</h2><p>{shipmentInsight.route?'Shipment origin and destination are shown from recorded coordinates or clearly labelled city-level estimates.':'Select an existing shipment to view its route, or use the recorded facility locations as geographic context.'}</p></div><WeatherJourneyMap visit={selected?.type==='logistics'?{origin:shipmentInsight.origin,location:shipmentInsight.destination,route:shipmentInsight.route}:undefined} fallbackHospitals={data.hospitals||[]} onRetry={()=>setJourneyRetry(x=>x+1)}/></section>
            {shipmentInsight.loading?<p className="empty">Building route and forecast checkpoints…</p>:shipmentInsight.routeWeather?.length?shipmentInsight.routeWeather.map(point=><article className="panel" key={point.label} style={{marginBottom:14,padding:18}}><div className="panel-head"><div><h2>{point.label}</h2><p>Forecast checkpoint along the shipment route</p></div><span className="tag teal">WEATHER CHECKPOINT</span></div>{point.forecast.map(w=><div className="workflow-alert" key={w.time}><div className="grow"><b>{new Date(w.time).toLocaleString([], {weekday:'long',hour:'numeric'})}</b><small>{w.temp}°C · Rain {w.rain}% · {w.mm} mm · Wind {w.wind} km/h · Gusts {w.gust} km/h · Thunder {w.thunder}% · Visibility {(w.visibility/1000).toFixed(1)} km</small></div><span className={'tag '+(w.rain>=60||w.wind>=45||w.gust>=65||w.thunder>=40||w.code>=95?'red':'green')}>{w.rain>=60||w.wind>=45||w.gust>=65||w.thunder>=40||w.code>=95?'RISK':'CLEAR'}</span></div>)}</article>):<div className="journey-retry-row" role="status"><span>{shipmentInsight.loading?'':shipmentInsight.error||shipmentInsight.routeError||'No shipment route or forecast data is currently available. The map still shows recorded facility references when available.'}</span>{selected?.type==='logistics'&&<button type="button" onClick={()=>setJourneyRetry(x=>x+1)}>Retry route and forecast</button>}</div>}
            <p className="empty">Forecasts are model estimates, not a carrier GPS feed. Route progress requires real tracking updates.</p>
          </>}
          <div className="panel-head"><div><h3>Decision guide</h3><p>Check forecast time against the planned journey or appointment. Treat risk flags as prompts for human review, not automatic dispatch or clinical decisions.</p></div></div>
        </section>
      </div>}
        <footer>CARE COMPASS · SYNTHETIC DATA ENVIRONMENT <span>Role: {user.role} · {dbStatus==='connected'?'PostgreSQL connected':'PostgreSQL connection unavailable'}</span></footer>
      </div>
    </main>

    <nav className="bottom-nav" style={{'--idx':navIndex,'--n':navModules.length}}>
      <i className="dock-pill"/>
      {navModules.map(([id,,Icon])=><button key={id} className={tab===id?'active':''} onClick={()=>go(id)}><Icon size={18}/><span>{shortLabel[id]}</span></button>)}
    </nav>
    <NursingCopilot apiBase={API_BASE} apiFetch={apiFetch}/>
    {canUseSarah&&<SarahAssistant apiBase={API_BASE} apiFetch={apiFetch} patients={data.patients} nurses={data.nurses} onRefresh={refreshDatabase} launch={h6Launch}/>}

    {emergencyAlert&&user?.role==='Nurse'&&<div className="urgent-drawer-scrim" onClick={()=>setEmergencyAlert(null)}>
      <aside className="urgent-response-drawer" role="dialog" aria-modal="true" aria-label="Patient emergency response" onClick={e=>e.stopPropagation()}>
        <div className="emergency-top"><span className="emergency-pulse"/><span>LIVE IOT ALERT · NURSE SPARK</span><button className="urgent-drawer-close" onClick={()=>setEmergencyAlert(null)}>×</button></div>
        <div className="emergency-head"><div><div className="emergency-kicker">PATIENT RESPONSE WORKFLOW</div><h1>{emergencyAlert.severity} patient alert</h1><p>Review the device event and progress through the response.</p></div><span className="emergency-critical">{emergencyAlert.severity}</span></div>
        <div className="emergency-patient"><div><small>PATIENT</small><strong>{data.patients.find(p=>p.id===emergencyAlert.patient_id)?.name||emergencyAlert.patient_id}</strong><span>{emergencyAlert.patient_id} · {(data.hospitals||[]).find(h=>h.hospital_id===emergencyAlert.hospital_id)?.hospital_name||emergencyAlert.hospital_id}</span></div><div><small>ALERT SOURCE</small><strong>Connected bedside monitor</strong><span>{emergencyAlert.risk_type} · {new Date(emergencyAlert.identified_datetime_utc||Date.now()).toLocaleTimeString()}</span><small>{activeEmergencyIntervention?.intervention_type||'Device event details unavailable'}</small></div></div>
        <div className="emergency-progress">{['Alert received','Acknowledge','Assessment','Bedside','Document','Resolve'].map((s,i)=><div className={i<=emergencyStep?'done':''} key={s}><i>{i<emergencyStep?'✓':i+1}</i><span>{s}</span></div>)}</div>
        <div className="emergency-action"><div><b>{['Alert received','Begin clinical assessment','Confirm bedside attendance','Record clinical observations','Verify stability and resolve','Response complete'][Math.min(emergencyStep,5)]}</b><p>{['The device has sent a patient safety event to the central command centre. Accept the alert to take ownership.','Begin assessment and place the patient risk under active monitoring.','Confirm that you have reached the bedside and assessed the patient.','Record the observations and actions taken during the response.','Confirm the patient is stable, complete the intervention and close the risk.','The intervention is completed and the patient risk is closed.'][Math.min(emergencyStep,5)]}</p></div>
          {emergencyStep===3&&<label className="emergency-note">Clinical observations / actions taken (demo session note)<textarea value={emergencyNote} onChange={e=>setEmergencyNote(e.target.value)} placeholder="Enter observations, assessment findings and actions taken..." rows={3}/></label>}
          <div className="emergency-buttons">
            {emergencyStep===0?<button disabled={emergencyBusy} onClick={()=>advanceEmergency('Nurse acknowledged critical alert',[{table:'intervention_cases',id:activeEmergencyIntervention?.intervention_id,patch:{status:'Acknowledged'}}].filter(x=>x.id))}>ACKNOWLEDGE & TAKE OWNERSHIP</button>
              :emergencyStep===1?<button disabled={emergencyBusy} onClick={()=>advanceEmergency('Clinical assessment started',[{table:'risk_register',id:emergencyAlert.id,patch:{status:'Monitoring'}},{table:'intervention_cases',id:activeEmergencyIntervention?.intervention_id,patch:{status:'In Progress'}}].filter(x=>x.id))}>START CLINICAL ASSESSMENT</button>
              :emergencyStep===2?<button disabled={emergencyBusy} onClick={()=>advanceEmergency('Nurse confirmed bedside attendance',[{table:'intervention_cases',id:activeEmergencyIntervention?.intervention_id,patch:{status:'In Progress'}}].filter(x=>x.id))}>CONFIRM BEDSIDE ATTENDANCE</button>
              :emergencyStep===3?<button disabled={emergencyBusy} onClick={()=>{if(!emergencyNote.trim()){notify('Enter clinical observations before continuing');return}advanceEmergency('Clinical response note captured in this demo session',[{table:'intervention_cases',id:activeEmergencyIntervention?.intervention_id,patch:{status:'In Progress'}}].filter(x=>x.id))}}>SAVE OBSERVATIONS & CONTINUE</button>
              :emergencyStep===4?<button disabled={emergencyBusy} onClick={()=>advanceEmergency('Patient stabilised and case resolved',[{table:'intervention_cases',id:activeEmergencyIntervention?.intervention_id,patch:{status:'Completed'}},{table:'risk_register',id:emergencyAlert.id,patch:{status:'Closed'}}].filter(x=>x.id))}>CONFIRM STABLE · RESOLVE CASE</button>
              :<button onClick={()=>setEmergencyAlert(null)}>CLOSE</button>}
            {emergencyBusy&&<span>Saving response…</span>}
          </div>
        </div>
        <div className="emergency-foot">Demonstration workflow only · Follow your organisation's clinical emergency protocols.</div>
      </aside>
    </div>}
    {urgentToastVisible&&urgentToast&&user?.role==='Nurse'&&<button className="urgent-toast" onClick={()=>{setEmergencyAlert({...urgentToast,id:urgentToast.risk_id,title:urgentToast.risk_type});setEmergencyStep(0);setEmergencyNote('');setUrgentToastVisible(false)}}><span className="urgent-live-dot"/><span><b>New {urgentToast.severity} patient alert</b><small>{urgentToast.risk_type} · {urgentToast.patient_id}</small><small>{getEmergencyIntervention({...urgentToast,id:urgentToast.risk_id})?.intervention_type||'Device event details loading?'}</small></span><strong>VIEW →</strong></button>}

    {selected&&<div className="overlay" onClick={()=>setSelected(null)}><div className="drawer" onClick={e=>e.stopPropagation()}>
      <div className="drawer-head"><div><div className="eyebrow">RECORD DETAILS</div><h2>{selected.record.name||selected.record.title||selected.record.id}</h2></div><button className="icon-button" aria-label="Close" onClick={()=>setSelected(null)}><X/></button></div>
      {selected.type==='patients'&&<PatientAnatomy patient={selected.record}/>}
      {selected.type==='patients'&&<PatientClinicalReport patient={selected.record}/>}
      <div className="detail-list">{Object.entries(selected.record).map(([k,v],i)=>v&&typeof v==='object'
        ?<div key={k} className="full" style={{'--i':i}}><small>{k.replaceAll('_',' ')} record</small><dl className="kv">{Object.entries(v).map(([a,b])=><div key={a}><dt>{a.replaceAll('_',' ')}</dt><dd>{String(b)}</dd></div>)}</dl></div>
        :<div key={k} style={{'--i':i}}><small>{k.replaceAll('_',' ')}</small><b>{String(v)}</b></div>)}</div>
      {selected.type==='nurse-risk'&&<div className="form-stack"><div className="tag red">NURSE SPARK · RISK RESPONSE</div><label>Risk status</label><select id="riskResponseStatus" defaultValue={selected.record.status}><option>Open</option><option>Monitoring</option><option>Escalated</option><option>Closed</option></select><button className="primary shine" disabled={workflowBusy} onClick={()=>persistWorkflowAction({table:'risk_register',id:selected.record.id,patch:{status:document.getElementById('riskResponseStatus').value},action:'Updated patient risk response'})}>{workflowBusy?'Saving…':'Save risk response'}</button></div>}
      {selected.type==='nurse-session'&&<div className="form-stack"><div className="tag teal">THERAPY SESSION</div><label>Visit outcome</label><select id="therapyStatus" defaultValue={selected.record.session_status}><option>Scheduled</option><option>Attended</option><option>Not Attended</option><option>Rescheduled</option><option>Missed</option><option>In Progress</option><option>Completed</option><option>Cancelled</option></select><label>New date and time (required when rescheduling)</label><input id="therapyRescheduleDate" type="datetime-local" defaultValue={(selected.record.safer?.time||selected.record.scheduled_datetime_utc)?new Date(new Date(selected.record.safer?.time||selected.record.scheduled_datetime_utc).getTime()-new Date().getTimezoneOffset()*60000).toISOString().slice(0,16):''}/><button className="primary shine" disabled={workflowBusy} onClick={()=>{const status=document.getElementById('therapyStatus').value;const date=document.getElementById('therapyRescheduleDate').value;if(status==='Rescheduled'&&!date){notify('Choose a new date and time for the rescheduled session');return}persistWorkflowAction({table:'therapy_sessions',id:selected.record.session_id,patch:{session_status:status,...(status==='Rescheduled'&&date?{scheduled_datetime_utc:new Date(date).toISOString()}:{})},action:'Updated therapy session'})}}>{workflowBusy?'Saving…':'Save visit outcome'}</button></div>}
      {selected.type==='nurse-intervention'&&<div className="form-stack"><div className="tag amber">CARE INTERVENTION</div><label>Intervention status</label><select id="interventionStatus" defaultValue={selected.record.status}><option>Assigned</option><option>Acknowledged</option><option>In Progress</option><option>Completed</option><option>Closed</option><option>Escalated</option></select><button className="primary shine" disabled={workflowBusy} onClick={()=>persistWorkflowAction({table:'intervention_cases',id:selected.record.intervention_id,patch:{status:document.getElementById('interventionStatus').value},action:'Updated nurse intervention'})}>{workflowBusy?'Saving…':'Save intervention status'}</button></div>}
      {selected.type==='patients'&&<div className="form-stack"><div className="tag teal">NURSE ASSIGNMENT · H6</div><small>{H6_ASSIGNMENT_NOTICE}</small>{!isH6EligiblePatient(selected.record.status)?<small>{H6_INELIGIBLE_NOTICE}</small>:canUseSarah?<button className="primary shine" onClick={()=>{setH6Launch({patientId:selected.record.id,nonce:Date.now()});setSelected(null)}}>Open H6 for this patient</button>:<small>Ask the Head Nurse to review this patient's nurse assignment in H6.</small>}</div>}
      {selected.type==='logistics'&&(()=>{const sh=selected.record.source||{};const supplier=(data.operations?.suppliers||[]).find(x=>x.supplier_id===sh.supplier_id);const phone=supplier?.phone_number||supplier?.contact_phone||supplier?.phone||supplier?.telephone||sh.delivery_partner_phone||sh.carrier_phone||'+1 (800) 555-'+String((Number(String(sh.supplier_id||'SUP001').replace(/\\D/g,''))||1)%9000+1000);const partner=supplier?.supplier_name||sh.delivery_partner||sh.carrier_name||sh.supplier_name||'Care Compass Demo Logistics';const contactIsDemo=!(supplier?.phone_number||supplier?.contact_phone||supplier?.phone||supplier?.telephone||sh.delivery_partner_phone||sh.carrier_phone);const related=(data.alerts||[]).filter(a=>((sh.scenario_id&&a.source?.scenario_id===sh.scenario_id)||[sh.origin_city,sh.destination_city].filter(Boolean).some(c=>JSON.stringify(a.source||{}).toLowerCase().includes(String(c).toLowerCase())))&&!['Resolved','Closed'].includes(a.status));const history=(data.operations.shipmentEvents||[]).filter(e=>e.shipment_id===selected.record.id).sort((a,b)=>new Date(b.event_datetime_utc||0)-new Date(a.event_datetime_utc||0)).slice(0,6);const forecast=shipmentInsight.weather||[];const risk=forecast.filter(w=>w.rain>=60||w.wind>=45);const dc=(data.operations?.distributionCenters||[]).find(x=>x.distribution_center_id===sh.distribution_center_id);const hospital=(data.hospitals||[]).find(x=>x.hospital_id===(sh.destination_hospital_id||sh.hospital_id));const mapQuery=encodeURIComponent((dc?.name||selected.record.origin)+' to '+(hospital?.hospital_name||selected.record.destination));return <div className="panel shipment-intelligence" style={{marginTop:16}}><div className="panel-head"><div><h2><MapPin/> Shipment tracking & arrival prediction</h2><p>Road-route estimate and destination weather forecast · live external data</p></div><span className="tag teal">{shipmentInsight.loading?'UPDATING':'TRACKING VIEW'}</span></div><div className="workflow-kpis"><div><small>DELIVERY PARTNER</small><strong>{partner}</strong></div><div><small>CONTACT</small><strong>{phone}{contactIsDemo?' · DEMO CONTACT':''}</strong></div><div><small>TRACKING NUMBER</small><strong>{sh.tracking_number||selected.record.tracking||'Not available'}</strong></div></div><div className="panel-head"><div><h3>Shipment movement feed</h3><p>Latest recorded shipment events from PostgreSQL</p></div><span className="tag teal">{history.length} EVENTS</span></div>{history.map((event,i)=><div className="workflow-alert" key={event.shipment_event_id||i}><div className="grow"><b>{event.event_status||'Shipment update'}</b><small>{event.event_datetime_utc?new Date(event.event_datetime_utc).toLocaleString():'Timestamp not recorded'} · {event.recorded_by||'System'}</small></div><span className="tag">{i===0?'LATEST':'HISTORY'}</span></div>)}{!history.length&&<p className="empty">No shipment movement events have been recorded yet. Status updates will appear here when saved.</p>}{shipmentInsight.loading?<p className="empty">Calculating road route and checking forecast…</p>:shipmentInsight.route?<><div className="workflow-kpis"><div><small>ROAD DISTANCE</small><strong>{shipmentInsight.route.km.toFixed(0)} km</strong></div><div><small>TRAVEL DURATION</small><strong>{Math.ceil(shipmentInsight.route.minutes/60)} hrs</strong></div><div><small>PREDICTED ARRIVAL</small><strong>{new Date(shipmentInsight.route.arrival).toLocaleString()}</strong></div></div><p className="empty">ETA is calculated from current road-route duration. It is an estimate, not carrier-confirmed GPS tracking.</p>{shipmentInsight.demoLocation&&<p className="empty">DEMO ROUTE LOCATION: {shipmentInsight.originName} → {shipmentInsight.destinationName}. City-level coordinates are estimated because exact coordinates were missing.</p>}<button className="secondary" disabled={workflowBusy} onClick={()=>persistWorkflowAction({table:'logistics_shipments',id:selected.record.id,patch:{shipment_status:selected.record.status,distribution_center_id:sh.distribution_center_id,estimated_delivery_utc:shipmentInsight.route.arrival},action:'Saved predicted shipment ETA'})}>{workflowBusy?'Saving…':'Save predicted ETA to shipment record'}</button></>:<p className="empty">{shipmentInsight.error||'Live route estimate unavailable. Recorded ETA: '+(selected.record.eta||'Not available')}</p>}<div className="panel-head"><div><h3>Weather along shipment route</h3><p>Open-Meteo forecast at origin, route midpoint and destination · next 24 hours</p></div><span className={'tag '+(shipmentInsight.routeRisk?'red':'green')}>{shipmentInsight.routeRisk?'ROUTE WEATHER RISK':'ROUTE CONDITIONS'}</span></div>{(shipmentInsight.routeWeather||[]).map(point=><div className="workflow-alert" key={point.label}><div className="grow"><b>{point.label}</b><small>{point.forecast[0]?new Date(point.forecast[0].time).toLocaleString()+' · ':''}{point.forecast[0]?.temp??'—'}°C · Rain {point.forecast[0]?.rain??'—'}% · Wind {point.forecast[0]?.wind??'—'} km/h · Gusts {point.forecast[0]?.gust??'—'} km/h · Visibility {point.forecast[0]?.visibility?((point.forecast[0].visibility/1000).toFixed(1)+' km'):'—'}</small></div><span className={'tag '+(point.forecast.some(w=>w.rain>=60||w.wind>=45||w.gust>=65||w.thunder>=40||(w.visibility>0&&w.visibility<1000)||w.code>=95)?'red':'green')}>{point.forecast.some(w=>w.rain>=60||w.wind>=45||w.gust>=65||w.thunder>=40||(w.visibility>0&&w.visibility<1000)||w.code>=95)?'WEATHER RISK':'MONITOR'}</span></div>)}{forecast.slice(0,8).map(w=><div className="workflow-alert" key={'dest-'+w.time}><div className="grow"><b>Destination · {new Date(w.time).toLocaleString([], {weekday:'short',hour:'numeric'})}</b><small>Rain {w.rain}% · {w.mm} mm · Wind {w.wind} km/h · Gusts {w.gust} km/h · Thunderstorm {w.thunder}%</small></div><span className={'tag '+(w.rain>=60||w.wind>=45||w.gust>=65||w.thunder>=40||w.code>=95?'red':'green')}>{w.rain>=60||w.wind>=45||w.gust>=65||w.thunder>=40||w.code>=95?'WEATHER RISK':'MONITOR'}</span></div>)}{!forecast.length&&!shipmentInsight.loading&&<p className="empty">Weather forecast unavailable for this destination.</p>}{risk.length>0&&<p className="empty">Potential weather disruption forecast in {risk.length} of the next 24 hours. Review before dispatch.</p>}<div className="panel-head"><div><h3>Linked resilience alerts</h3><p>Active alerts matching this shipment's scenario or route cities</p></div><span className="tag amber">{related.length} LINKED</span></div>{related.slice(0,8).map(a=><div className="workflow-alert" key={a.id}><div className="grow"><b>{a.title}</b><small>{a.facility} · {a.type||'Operational disruption'}</small></div><span className={'tag '+tagTone(a.severity)}>{a.severity}</span></div>)}{!related.length&&<p className="empty">No active resilience alerts currently match this shipment.</p>}<a className="text-button" href={'https://www.openstreetmap.org/search?query='+mapQuery} target="_blank" rel="noreferrer">Open shipment route map ↗</a></div>})()}
      {selected.type==='logistics'&&<div className="form-stack"><div className="tag amber">SHIPMENT OPERATIONS</div><label>Distribution centre</label><select id="shipmentDc" defaultValue={selected.record.source?.distribution_center_id||''}>{data.operations.distributionCenters.filter(dc=>dc.operational_status==='Operational').map(dc=>{const stock=data.operations.inventory.find(inv=>inv.distribution_center_id===dc.distribution_center_id&&String(inv.item_name).toLowerCase()===String(selected.record.source?.supply_category||'').toLowerCase());const current=dc.distribution_center_id===selected.record.source?.distribution_center_id;const enough=Number(stock?.available_qty||0)>=Number(selected.record.source?.quantity||0);return <option key={dc.distribution_center_id} value={dc.distribution_center_id} disabled={!current&&!enough}>{dc.name} · {dc.city}, {dc.state} · {stock?stock.available_qty+' available':'No matching stock'}{!current&&!enough?' · Insufficient':''}</option>})}</select><small>Alternative centres are selectable only when they are operational and have enough available stock for this shipment's supply category.</small><label>Shipment status</label><select id="shipmentStatus" defaultValue={selected.record.status}><option>Created</option><option>In Transit</option><option>Delayed</option><option>Rerouted</option><option>Delivered</option></select><button className="primary shine" disabled={workflowBusy} onClick={()=>{const status=document.getElementById('shipmentStatus').value;const dc=document.getElementById('shipmentDc').value;persistWorkflowAction({table:'logistics_shipments',id:selected.record.id,patch:{shipment_status:status,distribution_center_id:dc,...(status==='Delivered'?{actual_delivery_utc:new Date().toISOString()}:{})},action:'Shipment '+status,event:{shipment_id:selected.record.id,event_status:status==='Delivered'?'Delivered':status==='Rerouted'?'Rerouted':status}})}}>{workflowBusy?'Saving…':'Approve shipment update'}</button></div>}
      {selected.type==='ops'&&<div className="form-stack"><label>Assign technician</label><input id="techName" placeholder="Technician name" defaultValue="R. Patel"/><button className="primary shine" onClick={()=>update('devices',selected.record.id,{technician:document.getElementById('techName').value,status:'Service dispatched'},'Dispatched biomedical technician')}>Dispatch technician</button></div>}
      {selected.type==='staff'&&<div className="form-stack"><label>Update availability</label><select id="nurseStatus"><option>Available</option><option>On duty</option><option>Off duty</option><option>Delayed</option></select><button className="primary shine" onClick={()=>update('nurses',selected.record.id,{status:document.getElementById('nurseStatus').value},'Updated nurse availability')}>Save availability</button></div>}
      {selected.type==='resilience'&&<div className="form-stack"><label>Alert status</label><select id="alertStatus"><option>Active</option><option>Monitoring</option><option>Resolved</option></select><button className="primary shine" onClick={()=>update('alerts',selected.record.id,{status:document.getElementById('alertStatus').value},'Updated resilience alert')}>Update alert</button></div>}
    </div></div>}

    {modal?.kind==='alert'&&<div className="overlay centered" onClick={()=>setModal(null)}><div className="modal" onClick={e=>e.stopPropagation()}>
      <div className="drawer-head"><h2>Create resilience alert</h2><button className="icon-button" aria-label="Close" onClick={()=>setModal(null)}><X/></button></div>
      <div className="form-stack"><label>Alert title</label><input placeholder="Describe the operational event" onChange={e=>setModal(m=>({...m,title:e.target.value}))}/><label>Facility</label><input placeholder="Facility or network-wide" onChange={e=>setModal(m=>({...m,facility:e.target.value}))}/><label>Severity</label><select onChange={e=>setModal(m=>({...m,severity:e.target.value}))}><option>Moderate</option><option>High</option><option>Critical</option></select><button className="primary shine" onClick={createAlert}>Create alert</button></div>
    </div></div>}

    {user?.role==='Nurse'&&tab==='patients'&&<aside className="nurse-taskbar" role="region" aria-label="Unresolved patient alerts">
      <div className="nurse-taskbar-label"><span className="urgent-live-dot"/><span><b>CRITICAL ALERTS</b><small>{nurseAlerts.filter(r=>assignedPatientIds.has(r.patient_id)&&!['Closed','Resolved'].includes(r.status)).length+deviceMessages.filter(m=>assignedPatientIds.has(m.patient_id)&&m.message_status!=='Acknowledged').length} unresolved</small></span><button className="nurse-taskbar-refresh" onClick={refreshDatabase} title="Refresh alerts">↻</button></div>
      <div className="nurse-taskbar-track"><div className="nurse-taskbar-scroll">
        {nurseAlerts.filter(r=>assignedPatientIds.has(r.patient_id)&&!['Closed','Resolved'].includes(r.status)).sort((a,b)=>(a.severity==='Critical'?-1:1)-(b.severity==='Critical'?-1:1)).map(r=><button key={r.id} className={'nurse-task-chip '+(r.severity==='Critical'?'critical':'high')} onClick={()=>{setEmergencyAlert(r);setEmergencyStep(0);setEmergencyNote('')}}><b>{r.severity==='Critical'?'● CRITICAL':'▲ HIGH'}</b><span>{r.patient} · {r.title}</span><small>{r.status} · Open response →</small></button>)}
        {deviceMessages.filter(m=>assignedPatientIds.has(m.patient_id)&&m.message_status!=='Acknowledged').map(m=><button key={m.message_id} className="nurse-task-chip message" onClick={()=>document.querySelector('.patient-device-messages')?.scrollIntoView({behavior:'smooth',block:'center'})}><b>● PATIENT MESSAGE</b><span>{data.patients.find(p=>p.id===m.patient_id)?.name||m.patient_id} · {m.message_text}</span><small>Awaiting acknowledgement →</small></button>)}
        {!nurseAlerts.some(r=>assignedPatientIds.has(r.patient_id)&&!['Closed','Resolved'].includes(r.status))&&!deviceMessages.some(m=>assignedPatientIds.has(m.patient_id)&&m.message_status!=='Acknowledged')&&<span className="nurse-task-empty">No unresolved alerts or messages</span>}
      </div></div>
    </aside>}
    {toast&&<div className="toast" key={toast}><CheckCircle2 size={17}/>{toast}</div>}
  </div>
}
export default App
