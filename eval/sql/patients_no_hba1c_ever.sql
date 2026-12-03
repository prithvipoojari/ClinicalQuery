WITH anchor AS (SELECT CAST($as_of AS DATE) AS as_of)
SELECT COUNT(*) AS patient_count
FROM patients AS p
CROSS JOIN anchor
WHERE p.birthdate <= as_of
  AND (p.deathdate IS NULL OR p.deathdate > as_of)
  AND NOT EXISTS (
      SELECT 1 FROM observations AS o
      WHERE o.patient = p.id AND o.code = '4548-4' AND CAST(o.date AS DATE) <= as_of
  );
