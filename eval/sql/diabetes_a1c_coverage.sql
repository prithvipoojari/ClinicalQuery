-- Synthea type 2 diabetes (44054006): https://github.com/synthetichealth/synthea/blob/master/src/main/resources/modules/wellness_encounters.json
-- HbA1c (4548-4): https://loinc.org/4548-4
WITH anchor AS (
    SELECT CAST($as_of AS DATE) AS as_of
),
diabetes_patients AS (
    SELECT p.id
    FROM patients AS p
    CROSS JOIN anchor AS a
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
),
tested_patients AS (
    SELECT o.patient, MAX(CAST(o.date AS DATE)) AS last_a1c_date
    FROM observations AS o
    CROSS JOIN anchor AS a
    WHERE o.code = '4548-4'
      AND CAST(o.date AS DATE) BETWEEN a.as_of - INTERVAL '1 year' AND a.as_of
    GROUP BY o.patient
)
SELECT
    COUNT(*) AS diabetes_patient_count,
    COUNT(t.patient) AS a1c_tested_in_year_count,
    COUNT(*) FILTER (WHERE t.last_a1c_date >= a.as_of - 89) AS a1c_tested_in_90_days_count
FROM diabetes_patients AS d
LEFT JOIN tested_patients AS t ON t.patient = d.id
CROSS JOIN anchor AS a;
