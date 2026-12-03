WITH anchor AS (SELECT CAST($as_of AS DATE) AS as_of)
SELECT DISTINCT patient AS patient_id
FROM observations
CROSS JOIN anchor
WHERE code = 'CQ-UNUSED-2020'
  AND CAST(date AS DATE) BETWEEN as_of - 29 AND as_of
ORDER BY patient_id
LIMIT 10;
