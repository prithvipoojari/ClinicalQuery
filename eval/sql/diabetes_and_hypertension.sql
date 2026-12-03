-- Synthea type 2 diabetes (44054006) and hypertension (38341003):
-- https://github.com/synthetichealth/synthea/blob/master/src/main/resources/modules/wellness_encounters.json
-- The April 2020 sample uses essential hypertension (59621000): https://www.ncbi.nlm.nih.gov/medgen/88442
WITH anchor AS (
    SELECT CAST($as_of AS DATE) AS as_of
),
patients_with_both AS (
    SELECT c.patient
    FROM conditions AS c
    CROSS JOIN anchor AS a
    WHERE c.code IN ('44054006', '59621000', '38341003')
      AND CAST(c.start AS DATE) <= a.as_of
      AND (c.stop IS NULL OR CAST(c.stop AS DATE) > a.as_of)
    GROUP BY c.patient
    HAVING COUNT(*) FILTER (WHERE c.code = '44054006') > 0
       AND COUNT(*) FILTER (WHERE c.code IN ('59621000', '38341003')) > 0
)
SELECT COUNT(*) AS patient_count
FROM patients_with_both AS cohort
JOIN patients AS p ON p.id = cohort.patient
CROSS JOIN anchor AS a
WHERE p.birthdate <= a.as_of
  AND (p.deathdate IS NULL OR p.deathdate > a.as_of);
