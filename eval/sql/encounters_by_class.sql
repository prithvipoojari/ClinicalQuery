WITH anchor AS (
    SELECT CAST($as_of AS DATE) AS as_of
)
SELECT e.encounterclass AS encounter_class, COUNT(*) AS encounter_count
FROM encounters AS e
CROSS JOIN anchor AS a
WHERE CAST(e.start AS DATE) BETWEEN a.as_of - 89 AND a.as_of
GROUP BY e.encounterclass
ORDER BY encounter_class;
