-- Body mass index (39156-5): https://loinc.org/39156-5
WITH anchor AS (
    SELECT CAST($as_of AS DATE) AS as_of
)
SELECT COUNT(*) AS encounter_count
FROM encounters AS e
CROSS JOIN anchor AS a
WHERE e.encounterclass = 'wellness'
  AND CAST(e.start AS DATE) BETWEEN a.as_of - 89 AND a.as_of
  AND EXISTS (
      SELECT 1
      FROM observations AS o
      WHERE o.encounter = e.id
        AND o.patient = e.patient
        AND o.code = '39156-5'
        AND CAST(o.date AS DATE) <= a.as_of
  );
