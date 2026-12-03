WITH anchor AS (SELECT CAST($as_of AS DATE) AS as_of),
tested_twice AS (
    SELECT patient
    FROM observations
    CROSS JOIN anchor
    WHERE code = '4548-4'
      AND CAST(date AS DATE) BETWEEN as_of - INTERVAL '1 year' AND as_of
    GROUP BY patient
    HAVING COUNT(DISTINCT CAST(date AS DATE)) >= 2
)
SELECT COUNT(*) AS patient_count
FROM tested_twice;
