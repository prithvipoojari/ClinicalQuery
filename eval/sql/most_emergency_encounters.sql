WITH anchor AS (
    SELECT CAST($as_of AS DATE) AS as_of
)
SELECT e.patient AS patient_id, COUNT(*) AS emergency_encounter_count
FROM encounters AS e
CROSS JOIN anchor AS a
WHERE e.encounterclass = 'emergency'
  AND CAST(e.start AS DATE) BETWEEN a.as_of - INTERVAL '1 year' AND a.as_of
GROUP BY e.patient
ORDER BY emergency_encounter_count DESC, patient_id
LIMIT 5;
