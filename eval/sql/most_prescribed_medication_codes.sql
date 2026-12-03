WITH anchor AS (
    SELECT CAST($as_of AS DATE) AS as_of
)
SELECT m.code AS medication_code, COUNT(DISTINCT m.patient) AS patient_count
FROM medications AS m
CROSS JOIN anchor AS a
WHERE CAST(m.start AS DATE) BETWEEN a.as_of - INTERVAL '1 year' AND a.as_of
GROUP BY m.code
ORDER BY patient_count DESC, medication_code
LIMIT 5;
