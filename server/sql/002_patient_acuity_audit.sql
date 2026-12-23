-- Care Compass: READ-ONLY patient acuity and ICU source audit
-- Run this in the Care Compass PostgreSQL database before changing synthetic acuity labels.
-- This script does not UPDATE, INSERT, DELETE, or ALTER any records.

-- 1) Overall patient volume and distinct IDs.
SELECT
  COUNT(*) AS patient_rows,
  COUNT(DISTINCT patient_id) AS distinct_patients,
  COUNT(*) - COUNT(DISTINCT patient_id) AS duplicate_patient_id_rows
FROM public.patients;

-- 2) Exact source acuity distribution. Critical is intentionally not combined with High.
SELECT
  COALESCE(NULLIF(BTRIM(acuity_level), ''), '[missing]') AS acuity_level,
  COUNT(*) AS patient_count,
  COUNT(DISTINCT patient_id) AS distinct_patient_count
FROM public.patients
GROUP BY 1
ORDER BY
  CASE LOWER(COALESCE(BTRIM(acuity_level), ''))
    WHEN 'critical' THEN 1
    WHEN 'high' THEN 2
    WHEN 'moderate' THEN 3
    WHEN 'low' THEN 4
    ELSE 5
  END;

-- 3) Acuity by encounter type: do not infer ICU from encounter_type.
SELECT
  COALESCE(NULLIF(BTRIM(acuity_level), ''), '[missing]') AS acuity_level,
  COALESCE(NULLIF(BTRIM(encounter_type), ''), '[missing]') AS encounter_type,
  COUNT(DISTINCT patient_id) AS distinct_patients
FROM public.patients
GROUP BY 1, 2
ORDER BY 1, 2;

-- 4) Acuity by discharge status, to expose scope/active-census confusion.
SELECT
  COALESCE(NULLIF(BTRIM(acuity_level), ''), '[missing]') AS acuity_level,
  COALESCE(NULLIF(BTRIM(discharge_status), ''), '[missing]') AS discharge_status,
  COUNT(DISTINCT patient_id) AS distinct_patients
FROM public.patients
GROUP BY 1, 2
ORDER BY 1, 2;

-- 5) Risk-score distribution by acuity. This is diagnostic only; risk_score
--    is not used here to automatically reclassify clinical acuity.
SELECT
  COALESCE(NULLIF(BTRIM(acuity_level), ''), '[missing]') AS acuity_level,
  COUNT(DISTINCT patient_id) AS distinct_patients,
  MIN(risk_score) AS min_risk_score,
  ROUND(AVG(risk_score)::numeric, 2) AS avg_risk_score,
  PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY risk_score) AS median_risk_score,
  MAX(risk_score) AS max_risk_score
FROM public.patients
GROUP BY 1
ORDER BY 1;

-- 6) Facility-reported ICU bed occupancy. This is a facility metric, not a
--    patient-level ICU census. No patient ICU location is inferred.
SELECT
  COUNT(*) AS facilities,
  SUM(COALESCE(icu_beds, 0)) AS total_icu_beds,
  SUM(COALESCE(icu_occupied_beds, 0)) AS total_icu_beds_occupied
FROM public.hospitals;

-- 7) Check whether patient-level care-location columns exist before building
--    an ICU / Step-down / Ward patient census.
SELECT column_name, data_type
FROM information_schema.columns
WHERE table_schema = 'public'
  AND table_name = 'patients'
  AND (
    column_name ILIKE '%unit%'
    OR column_name ILIKE '%ward%'
    OR column_name ILIKE '%icu%'
    OR column_name ILIKE '%location%'
    OR column_name ILIKE '%bed%'
    OR column_name ILIKE '%department%'
  )
ORDER BY ordinal_position;
