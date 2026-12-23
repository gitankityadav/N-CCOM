# Clinical Classification, Vertical Taxonomy and Copilot Delivery Plan

## Scope and safety
This plan is based on the fields currently present in `src/data/workbook-sample.json`. It does not authorise changing patient acuity values. All records are synthetic. Production clinical definitions, acuity thresholds and escalation rules require approval from the clinical governance owner.

## 1. Verified source fields

### Patients
Available: `patient_id`, `hospital_id`, `assigned_nurse_id`, `encounter_type`, `primary_condition`, `acuity_level`, `risk_score`, `readmission_risk_30d`, `admission_datetime_utc`, `discharge_status`.

Not present in the patient master: an explicit unit/bed, ICU admission flag, ward assignment, clinical service line, ICU-vs-ED critical-care designation, or approved acuity scoring provenance.

### Hospitals
Available: `hospital_type`, `licensed_beds`, `occupied_beds`, `occupancy_rate`, `icu_beds`, `icu_occupied_beds`, `ed_capacity`.

These support facility-level ICU bed occupancy and ED capacity. They do not identify which patient occupies an ICU bed.

### Nurses
Available: `department`, `specialty`, `shift`, `employment_status`, `patient_assignment_capacity`, `current_patient_load`, `license_state`.

No explicit IC/manager classification or seniority/grade field is present. Do not infer seniority from job title or specialty.

## 2. Clinical classification model

Keep independent dimensions:
1. Clinical acuity: Critical / High / Moderate / Low (retain source values until clinically validated).
2. Encounter type: Emergency / Inpatient / Observation / Outpatient (current source values).
3. Care location: ICU / Step-down / Emergency / General Ward / OR-PACU / Other — requires a new validated patient-location or encounter-unit source field.
4. Clinical service: e.g. Cardiac, Respiratory, Neurology, Oncology, Surgical, General Medicine — requires a validated source field or governed mapping from primary condition.
5. Risk signals: risk-register severity, device alarms and overdue care activities remain separate indicators; do not silently overwrite acuity.

Critical acuity must not be equated with ICU occupancy. ICU occupied-bed totals are facility-level operational metrics, not patient-level ICU census. Emergency encounter is not synonymous with critical acuity.

## 3. Vertical taxonomy proposal

Keep six top-level navigation/reporting groups:
- Clinical Care
- Nursing Operations
- Medical Devices
- Logistics & Supply Chain
- Service Operations
- Resilience & Emergency Management

Use existing detailed modules, departments, specialties and scenarios as drill-down dimensions, not additional top-level verticals. Confirm ownership and mappings with the business owner before changing existing navigation.

## 4. Filter contract

Multi-select filters should be independent and composable:
- Vertical (six parent groups)
- Encounter type
- Clinical acuity
- Hospital/facility
- Hospital type
- Department
- Specialty
- Shift
- Employment status
- Care setting (only after source field exists)
- Employee classification IC / Manager (only after HR field exists)
- Seniority level (only after HR grade/level field exists)

Within one filter group, selections use OR. Across groups, filters use AND. All cards, charts, tables and exports must use the same filtered dataset. Include Clear all, selected-filter chips, result count and empty state.

## 5. Patient count reconciliation

The checked bundled preview contains 100 patients, not the full production/network census. In that preview, source acuity counts are: Critical 5, High 26, Moderate 35, Low 34. Encounter counts are Emergency 20, Inpatient 29, Observation 19, Outpatient 32. This preview is not a claim about the live database.

The reported 1,500 Critical count must be investigated against the live PostgreSQL query, active/discharged scope, duplicate joins, aggregation grain, and source labels before any correction. Never reduce it by arbitrary percentage or reclassify patients without source evidence and clinical approval.

## 6. Copilot implementation status

A floating Nursing Copilot interface and dedicated authenticated chat API route have been added. The API calls an OpenAI-compatible Chat Completions endpoint only when `OPENAI_API_KEY` is configured; `OPENAI_MODEL` is optional (default `gpt-4.1-mini`). The route currently provides nursing workflow/knowledge assistance and deliberately does not claim live patient-record access.

Not yet implemented: RAG over approved policy/SOP documents, patient-context retrieval, operational tool calling, audit of conversations, and human-approved workflow actions. These require approved knowledge sources, access policy, retention/privacy decisions and API contracts. Do not send identifiable patient data to the model until the organisation has approved the vendor, data-processing terms and safeguards.

## 7. Delivery sequence
1. Run live DB audit: patient counts by acuity x encounter type x discharge status; verify distinct patient IDs; compare risk-register counts; compare hospital ICU occupancy totals.
2. Obtain clinical sign-off for acuity semantics and location/service mappings.
3. Add patient encounter-unit/location and clinical-service fields only after identifying authoritative source systems.
4. Obtain HR source fields for IC/Manager and seniority; do not fabricate them.
5. Implement one shared filter state and server-side filtering/pagination.
6. Replace ambiguous critical-care totals with distinct acuity, encounter and facility ICU occupancy metrics.
7. Expand Copilot with approved RAG sources, scoped read-only tools and citations.
8. Add human-confirmed workflow actions only through existing audited endpoints.
9. Validate role access, counts, responsive layouts, H6 regression and performance.

## 8. Acceptance tests
- Critical acuity and ICU census are never presented as equivalent.
- Patient-level ICU lists require an actual patient location/encounter-unit source.
- IC and seniority filters remain hidden/disabled until authoritative fields exist.
- All filter combinations return consistent counts across cards, charts and tables.
- Copilot reports when information is general guidance vs live database evidence.
- H6 recommendation, approval, rejection and audit behaviour remain unchanged.
- No production data is modified by the classification audit.
