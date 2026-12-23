import {useMemo,useState} from 'react'
import {Activity,Info,HeartPulse} from 'lucide-react'
import './patient-anatomy.css'

const regions=[
  {id:'brain',label:'Neurological',keywords:/neurolog|brain|stroke|migraine|seizure|cognitive|dementia|alzheimer|parkinson|epilep/i,points:[[50,7]]},
  {id:'heart',label:'Cardiovascular',keywords:/cardio|heart|hypertension|blood pressure|arrhythmia|coronary|cardiac|heart failure/i,points:[[51,28]]},
  {id:'lungs',label:'Respiratory',keywords:/respirat|lung|asthma|copd|pneumonia|oxygen|bronch|pulmonary/i,points:[[47,24],[55,24]]},
  {id:'abdomen',label:'Abdominal / digestive / renal',keywords:/renal|kidney|liver|hepatic|gastro|pancrea|stomach|bowel|intestinal|abdom|dialysis|ckd|colitis|crohn|ulcer/i,points:[[50,41]]},
  {id:'joints',label:'Musculoskeletal',keywords:/musculoskelet|bone|joint|muscle|arthritis|fracture|mobility|osteo|spine|orthop|sprain/i,points:[[37,26],[63,26],[27,40],[73,40],[43,51],[57,51],[39,68],[61,68]]},
]

function patientConditions(patient){
  const source=patient?.source||{}
  const values=[patient?.detail==='Synthetic patient record'?undefined:patient?.detail,source.primary_condition,source.secondary_condition,source.comorbidities,source.diagnosis,source.diagnoses,source.medical_history,source.clinical_focus]
  return values.flatMap(value=>Array.isArray(value)?value:[value]).filter(value=>typeof value==='string'&&value.trim()).join(' · ')
}

export default function PatientAnatomy({patient}){
  const [active,setActive]=useState('')
  const conditions=useMemo(()=>patientConditions(patient),[patient])
  const matched=regions.filter(region=>region.keywords.test(conditions))
  const activeRegion=regions.find(region=>region.id===active)

  return <section className="patient-anatomy-card" aria-labelledby="patient-anatomy-title">
    <div className="patient-anatomy-head">
      <div><span className="patient-anatomy-kicker"><Activity size={13}/> PATIENT BODY MAP</span><h3 id="patient-anatomy-title">Clinical anatomy overview</h3><p>Condition markers reflect this patient's recorded clinical data.</p></div>
      <span className="patient-anatomy-live">PATIENT-SPECIFIC</span>
    </div>
    <div className="patient-anatomy-layout">
      <div className="anatomy-figure-wrap">
        <div className="anatomy-stage" role="img" aria-label="Realistic clinical anatomy model with patient-specific condition markers">
          <div className="anatomy-model-motion">
            <img className="anatomy-figure" src="/assets/patient-anatomy-model.png" alt="" />
            {matched.flatMap(region=>region.points.map(([x,y],index)=><button key={`${region.id}-${index}`} type="button" className={`anatomy-hotspot hotspot-${region.id}${active===region.id?' selected':''}`} style={{'--hotspot-x':`${x}%`,'--hotspot-y':`${y}%`}} aria-label={`${region.label} affected area`} aria-pressed={active===region.id} onClick={()=>setActive(region.id)}><span className="hotspot-halo"/><span className="hotspot-dot"/></button>))}
          </div>
        </div>
        <div className="anatomy-legend"><span><i/> Recorded condition area</span><span><i className="legend-muted"/> No mapped condition</span></div>
      </div>
      <div className="anatomy-condition-panel">
        <div className="anatomy-condition-title"><HeartPulse size={17}/> Recorded condition areas</div>
        {matched.length?matched.map(region=><button key={region.id} type="button" className={`anatomy-condition-row${active===region.id?' active':''}`} aria-pressed={active===region.id} onClick={()=>setActive(region.id)}><span className={`condition-pulse condition-${region.id}`}/><span>{region.label}</span><b>View</b></button>):<div className="anatomy-empty"><Info size={18}/><div><p>No condition could be mapped to a body region from the available record.</p><small>Unavailable fields are not inferred.</small></div></div>}
        {activeRegion&&<div className="anatomy-detail"><b>{activeRegion.label}</b><p>{conditions||'Unavailable in patient record.'}</p><small>Source: patient record. Confirm clinical details in the medical record.</small></div>}
        {!!conditions&&<div className="anatomy-source"><span>Recorded conditions</span><p>{conditions}</p></div>}
      </div>
    </div>
    <p className="anatomy-disclaimer">Visual reference only · Not a diagnostic image or substitute for clinical assessment.</p>
  </section>
}
