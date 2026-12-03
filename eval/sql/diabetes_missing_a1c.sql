-- Synthea type 2 diabetes (44054006): https://github.com/synthetichealth/synthea/blob/master/src/main/resources/modules/wellness_encounters.json
-- HbA1c (4548-4): https://loinc.org/4548-4
WITH anchor AS (
    SELECT CAST($as_of AS DATE) AS as_of
),
latest_a1c AS (
    SELECT o.patient, MAX(CAST(o.date AS DATE)) AS last_a1c_date
    FROM observations AS o
    CROSS JOIN anchor AS a
    WHERE o.code = '4548-4'
      AND CAST(o.date AS DATE) <= a.as_of
    GROUP BY o.patient
)
SELECT p.id AS patient_id, lab.last_a1c_date
FROM patients AS p
CROSS JOIN anchor AS a
LEFT JOIN latest_a1c AS lab ON lab.patient = p.id
WHERE p.birthdate <= a.as_of
  AND (p.deathdate IS NULL OR p.deathdate > a.as_of)
  AND EXISTS (
      SELECT 1
      FROM conditions AS c
      WHERE c.patient = p.id
        AND c.code = '44054006'
        AND CAST(c.start AS DATE) <= a.as_of
        AND (c.stop IS NULL OR CAST(c.stop AS DATE) > a.as_of)
  )
  AND (
      lab.last_a1c_date IS NULL
      OR lab.last_a1c_date < a.as_of - INTERVAL '1 year'
  )
ORDER BY patient_id
LIMIT 20;
