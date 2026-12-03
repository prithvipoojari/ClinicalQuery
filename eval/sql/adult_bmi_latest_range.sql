WITH anchor AS (SELECT CAST($as_of AS DATE) AS as_of),
recorded_bmi AS (
    SELECT o.patient, o.date AS recorded_at, TRY_CAST(o.value AS DOUBLE) AS bmi
    FROM observations AS o
    JOIN patients AS p ON p.id = o.patient
    CROSS JOIN anchor
    WHERE o.code = '39156-5' AND o.units = 'kg/m2'
      AND CAST(o.date AS DATE) <= as_of
      AND p.birthdate + INTERVAL '18 years' <= as_of
      AND (p.deathdate IS NULL OR p.deathdate > as_of)
),
latest_bmi AS (
    SELECT bmi
    FROM recorded_bmi
    WHERE ISFINITE(bmi)
    QUALIFY ROW_NUMBER() OVER (
        PARTITION BY patient ORDER BY recorded_at DESC, bmi DESC
    ) = 1
)
SELECT ROUND(MIN(bmi), 2) AS min_bmi, ROUND(MAX(bmi), 2) AS max_bmi
FROM latest_bmi;
