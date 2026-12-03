WITH anchor AS (SELECT CAST($as_of AS DATE) AS as_of)
SELECT COUNT(DISTINCT patient) AS patient_count
FROM encounters
CROSS JOIN anchor
WHERE encounterclass = 'emergency'
  AND CAST(start AS DATE) BETWEEN as_of - 29 AND as_of;
