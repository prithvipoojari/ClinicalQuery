WITH anchor AS (SELECT CAST($as_of AS DATE) AS as_of)
SELECT m.code AS medication_code, COUNT(DISTINCT m.patient) AS patient_count
FROM medications AS m
JOIN patients AS p ON p.id = m.patient
CROSS JOIN anchor
WHERE CAST(m.start AS DATE) <= as_of
  AND (m.stop IS NULL OR CAST(m.stop AS DATE) > as_of)
  AND p.birthdate <= as_of
  AND (p.deathdate IS NULL OR p.deathdate > as_of)
GROUP BY m.code
ORDER BY patient_count DESC, medication_code
LIMIT 5;
