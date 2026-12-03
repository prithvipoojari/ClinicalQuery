WITH anchor AS (SELECT CAST($as_of AS DATE) AS as_of)
SELECT COUNT(DISTINCT patient) AS patient_count
FROM conditions
CROSS JOIN anchor
WHERE code = '44054006'
  AND CAST(start AS DATE) <= as_of
  AND CAST(stop AS DATE) <= as_of;
