import { useEffect, useState } from 'react'
import { ArrowLeft, Bot, X } from 'lucide-react'
import H6NurseAgent from './H6NurseAgent'
import SarahAgentWorkspace from './SarahAgentWorkspace'
import sarahRobot from '../assets/sarah_robot.png'

const agents = [
  { id: 'h6', code: 'H6_NURSE_ASSIGNMENT', label: 'H6 Nurse Assignment Agent', active: true },
  { id: 'patient-care', code: 'PATIENT_CARE', label: 'Patient Care Agent', active: true },
  { id: 'clinical-alert', code: 'CLINICAL_ALERT', label: 'Clinical Alert Agent', active: true },
  { id: 'care-planning', code: 'CARE_PLANNING', label: 'Care Planning Agent', active: true },
  { id: 'handover', code: 'HANDOVER', label: 'Handover Agent', active: true },
  { id: 'operations-copilot', code: 'OPERATIONS_COPILOT', label: 'Operations Copilot', active: true },
]

export default function SarahAssistant({ apiBase, apiFetch, patients, nurses, onRefresh, launch }) {
  const [open, setOpen] = useState(false)
  const [selectedAgent, setSelectedAgent] = useState('')
  const [launchPatientId, setLaunchPatientId] = useState('')

  // Other screens hand nurse-assignment requests to H6 with a patient preselected.
  // The preselection lasts only for that hand-off; closing or going back clears it.
  useEffect(() => {
    if (!launch?.patientId) return
    setLaunchPatientId(launch.patientId)
    setOpen(true)
    setSelectedAgent('h6')
  }, [launch?.nonce])

  function showAgentList() { setSelectedAgent(''); setLaunchPatientId('') }
  function closePanel() { setOpen(false); showAgentList() }
  const selected = agents.find(agent => agent.id === selectedAgent)

  return <>
    {open && <section className="sarah-assistant-panel" id="sarah-assistant-dialog" role="dialog" aria-modal="false" aria-labelledby="sarah-assistant-title">
      <header className="sarah-assistant-header">
        {selectedAgent
          ? <button className="sarah-assistant-back" onClick={showAgentList} aria-label="Back to Sarah agents"><ArrowLeft size={18}/></button>
          : <span className="sarah-assistant-header-icon"><Bot size={19}/></span>}
        <div className="sarah-assistant-heading">
          <strong id="sarah-assistant-title">Sarah AI Assistant</strong>
          <small>{selected?.label || 'Care Compass Nursing Assistant'}</small>
        </div>
        <button className="sarah-assistant-close" onClick={closePanel} aria-label="Close Sarah AI Assistant"><X size={19}/></button>
      </header>
      <div className="sarah-assistant-content">
        {!selectedAgent ? <>
          <p className="sarah-assistant-greeting">Hi Emily! How can I help you today?</p>
          <div className="sarah-assistant-options">
            {agents.map(agent => <button key={agent.id} className="sarah-assistant-option" onClick={() => setSelectedAgent(agent.id)}>
              <span>{agent.label}</span><small>{agent.active ? 'Available' : 'Coming Soon'}</small>
            </button>)}
          </div>
        </> : selectedAgent === 'h6'
          ? <H6NurseAgent key={launch?.nonce || 'h6'} apiBase={apiBase} apiFetch={apiFetch} patients={patients} nurses={nurses} onRefresh={onRefresh} initialPatientId={launchPatientId}/>
          : <SarahAgentWorkspace agent={selected} apiBase={apiBase} apiFetch={apiFetch}/>}
      </div>
    </section>}
    <button className={'sarah-assistant-launcher'+(open?' is-open':'')} onClick={() => open ? closePanel() : setOpen(true)} aria-label={open ? 'Close Sarah AI Assistant' : 'Open Sarah AI Assistant'} aria-expanded={open} aria-controls="sarah-assistant-dialog" title="Sarah AI Assistant">
      <img src={sarahRobot} alt="Sarah, AI nursing assistant"/>
    </button>
  </>
}
