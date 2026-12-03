WITH anchor AS (SELECT CAST($as_of AS DATE) AS as_of)
SELECT COUNT(*) AS prescription_count, COUNT(DISTINCT patient) AS patient_count
FROM medications
CROSS JOIN anchor
WHERE CAST(start AS DATE) BETWEEN as_of - 29 AND as_of;
