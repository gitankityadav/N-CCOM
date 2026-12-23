import {ClipboardList,FileText} from 'lucide-react'
import './patient-clinical-report.css'

const unavailable='Unavailable in patient record'
const valueText=value=>value===null||value===undefined||value===''?unavailable:Array.isArray(value)?(value.length?value.join(', '):unavailable):String(value)
const percent=value=>value===null||value===undefined||value===''||!Number.isFinite(Number(value))?unavailable:`${(Number(value)*100).toFixed(0)}%`
const dateText=value=>{if(!value)return unavailable;const date=new Date(value);return Number.isNaN(date.getTime())?unavailable:date.toLocaleString([], {dateStyle:'medium',timeStyle:'short'})}

export default function PatientClinicalReport({patient}){
  const record=patient?.source||{}
  const diagnosis=record.primary_condition||(patient?.detail&&patient.detail!=='Synthetic patient record'?patient.detail:undefined)
  const additional=[record.secondary_condition,record.comorbidities,record.diagnosis,record.diagnoses,record.medical_history].flatMap(value=>Array.isArray(value)?value:[value]).filter(value=>typeof value==='string'&&value.trim())
  const reportRows=[
    ['Patient ID',record.patient_id||patient?.id],
    ['Age',record.age===null||record.age===undefined?'':`${record.age} years`],
    ['Sex at birth',record.sex_at_birth],
    ['Primary diagnosis / condition',diagnosis],
    ['Additional diagnoses / conditions',additional.length?additional.join(' · '):''],
    ['Encounter type',record.encounter_type],
    ['Acuity level',record.acuity_level],
    ['Admission date',dateText(record.admission_datetime_utc)],
    ['Discharge status',record.discharge_status],
    ['Recorded risk score',percent(record.risk_score)],
    ['30-day readmission risk',percent(record.readmission_risk_30d)],
    ['Clinical note',record.clinical_note||record.clinical_notes||record.notes],
  ]

  return <section className="patient-clinical-report" aria-labelledby="patient-clinical-report-title">
    <header className="patient-clinical-report-head"><div className="patient-clinical-report-icon"><FileText size={17}/></div><div><span>MEDICAL REPORT</span><h3 id="patient-clinical-report-title">Clinical report</h3><p>Summary of fields recorded for this patient.</p></div><ClipboardList className="patient-clinical-report-mark" size={20}/></header>
    <dl className="patient-clinical-report-grid">{reportRows.map(([label,value])=><div key={label} className={label==='Primary diagnosis / condition'||label==='Additional diagnoses / conditions'||label==='Clinical note'?'report-field-wide':''}><dt>{label}</dt><dd>{valueText(value)}</dd></div>)}</dl>
    {record.synthetic_record===true&&<p className="patient-clinical-report-source">Source: patient record · This record is marked as synthetic.</p>}
  </section>
}
