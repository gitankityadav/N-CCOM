-- Care Compass synthetic ICU distribution.
-- Run against the Care Compass PostgreSQL database after taking a backup.
-- The 100-hospital demo network is assigned 200 ICU beds total and 189 occupied.
-- Remaining licensed beds remain unchanged as non-ICU hospital capacity.
-- Dashboard continues to display only the occupied ICU total.
BEGIN;

WITH ranked AS (
  SELECT hospital_id,
         ROW_NUMBER() OVER (ORDER BY hospital_id) AS rn,
         COUNT(*) OVER () AS hospital_count
  FROM public.hospitals
),
allocation AS (
  SELECT hospital_id,
         (200 / NULLIF(hospital_count, 0))
           + CASE WHEN rn <= (200 % NULLIF(hospital_count, 0)) THEN 1 ELSE 0 END AS new_icu_beds,
         (189 / NULLIF(hospital_count, 0))
           + CASE WHEN rn <= (189 % NULLIF(hospital_count, 0)) THEN 1 ELSE 0 END AS new_icu_occupied
  FROM ranked
)
UPDATE public.hospitals AS h
SET icu_beds = a.new_icu_beds,
    icu_occupied_beds = LEAST(a.new_icu_occupied, a.new_icu_beds)
FROM allocation AS a
WHERE h.hospital_id = a.hospital_id;

COMMIT;

-- Verify the network totals. For the 100-hospital demo data, expect 200 / 189.
SELECT COUNT(*) AS hospitals,
       SUM(icu_beds) AS total_icu_beds,
       SUM(icu_occupied_beds) AS occupied_icu_beds,
       SUM(licensed_beds) AS total_licensed_beds,
       SUM(occupied_beds) AS total_hospital_occupied_beds
FROM public.hospitals;
