WITH anchor AS (SELECT CAST($as_of AS DATE) AS as_of),
both_classes AS (
    SELECT patient
    FROM encounters
    CROSS JOIN anchor
    WHERE encounterclass IN ('emergency', 'wellness')
      AND CAST(start AS DATE) BETWEEN as_of - 89 AND as_of
    GROUP BY patient
    HAVING COUNT(DISTINCT encounterclass) = 2
)
SELECT COUNT(*) AS patient_count
FROM both_classes;
