WITH anchor AS (SELECT CAST($as_of AS DATE) AS as_of)
SELECT reasoncode AS reason_code, COUNT(*) AS prescription_count
FROM medications
CROSS JOIN anchor
WHERE reasoncode IS NOT NULL
  AND CAST(start AS DATE) BETWEEN as_of - 89 AND as_of
GROUP BY reasoncode
ORDER BY prescription_count DESC, reason_code
LIMIT 5;
