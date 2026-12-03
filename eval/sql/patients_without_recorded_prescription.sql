WITH anchor AS (SELECT CAST($as_of AS DATE) AS as_of)
SELECT COUNT(*) AS patient_count
FROM patients AS p
CROSS JOIN anchor
WHERE p.birthdate <= as_of
  AND (p.deathdate IS NULL OR p.deathdate > as_of)
  AND NOT EXISTS (
      SELECT 1 FROM medications AS m
      WHERE m.patient = p.id AND CAST(m.start AS DATE) <= as_of
  );
