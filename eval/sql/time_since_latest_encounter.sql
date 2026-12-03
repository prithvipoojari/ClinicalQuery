WITH anchor AS (SELECT CAST($as_of AS DATE) AS as_of),
latest_encounters AS (
    SELECT e.patient, MAX(CAST(e.start AS DATE)) AS latest_encounter_date
    FROM encounters AS e
    JOIN patients AS p ON p.id = e.patient
    CROSS JOIN anchor
    WHERE CAST(e.start AS DATE) <= as_of
      AND p.birthdate <= as_of
      AND (p.deathdate IS NULL OR p.deathdate > as_of)
    GROUP BY e.patient
)
SELECT patient AS patient_id, latest_encounter_date, as_of - latest_encounter_date AS days_since
FROM latest_encounters
CROSS JOIN anchor
ORDER BY days_since DESC, patient_id
LIMIT 5;
