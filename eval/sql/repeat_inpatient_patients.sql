WITH anchor AS (SELECT CAST($as_of AS DATE) AS as_of),
repeat_visits AS (
    SELECT patient
    FROM encounters
    CROSS JOIN anchor
    WHERE encounterclass = 'inpatient'
      AND CAST(start AS DATE) BETWEEN as_of - INTERVAL '1 year' AND as_of
    GROUP BY patient
    HAVING COUNT(*) >= 2
)
SELECT COUNT(*) AS patient_count
FROM repeat_visits;
