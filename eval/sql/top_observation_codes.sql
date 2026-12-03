SELECT code AS observation_code, COUNT(*) AS observation_count
FROM observations
GROUP BY code
ORDER BY observation_count DESC, observation_code
LIMIT 5;
