WITH anchor AS (SELECT CAST($as_of AS DATE) AS as_of)
SELECT
    CAST(DATE_TRUNC('month', date) AS DATE) AS month_start,
    COUNT(DISTINCT patient) AS patient_count
FROM observations
CROSS JOIN anchor
WHERE code = '4548-4'
  AND CAST(date AS DATE) BETWEEN as_of - 89 AND as_of
GROUP BY month_start
ORDER BY month_start;
