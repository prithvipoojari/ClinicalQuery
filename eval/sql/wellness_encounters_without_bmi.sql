WITH anchor AS (SELECT CAST($as_of AS DATE) AS as_of)
SELECT COUNT(*) AS encounter_count
FROM encounters AS e
CROSS JOIN anchor
WHERE e.encounterclass = 'wellness'
  AND CAST(e.start AS DATE) BETWEEN as_of - 89 AND as_of
  AND NOT EXISTS (
      SELECT 1
      FROM observations AS o
      WHERE o.encounter = e.id AND o.patient = e.patient
        AND o.code = '39156-5' AND CAST(o.date AS DATE) <= as_of
  );
