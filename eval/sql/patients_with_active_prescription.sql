WITH anchor AS (
    SELECT CAST($as_of AS DATE) AS as_of
)
SELECT COUNT(*) AS patient_count
FROM patients AS p
CROSS JOIN anchor AS a
WHERE p.birthdate <= a.as_of
  AND (p.deathdate IS NULL OR p.deathdate > a.as_of)
  AND EXISTS (
      SELECT 1
      FROM medications AS m
      WHERE m.patient = p.id
        AND CAST(m.start AS DATE) <= a.as_of
        AND (m.stop IS NULL OR CAST(m.stop AS DATE) > a.as_of)
  );
