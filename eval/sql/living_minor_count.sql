WITH anchor AS (SELECT CAST($as_of AS DATE) AS as_of)
SELECT COUNT(*) AS patient_count
FROM patients
CROSS JOIN anchor
WHERE birthdate <= as_of
  AND birthdate + INTERVAL '18 years' > as_of
  AND (deathdate IS NULL OR deathdate > as_of);
