SELECT type AS observation_type, COUNT(*) AS observation_count
FROM observations
WHERE encounter IS NULL
GROUP BY type
ORDER BY observation_type NULLS LAST;
