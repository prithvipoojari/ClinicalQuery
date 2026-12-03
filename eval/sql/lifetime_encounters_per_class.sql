SELECT encounterclass AS encounter_class, COUNT(*) AS encounter_count
FROM encounters
GROUP BY encounterclass
ORDER BY encounter_class;
