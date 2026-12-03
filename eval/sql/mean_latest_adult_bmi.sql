-- Body mass index (39156-5): https://loinc.org/39156-5
WITH anchor AS (
    SELECT CAST($as_of AS DATE) AS as_of
),
adult_bmi AS (
    SELECT o.patient, o.date AS recorded_at, TRY_CAST(o.value AS DOUBLE) AS bmi
    FROM observations AS o
    JOIN patients AS p ON p.id = o.patient
    CROSS JOIN anchor AS a
    WHERE o.code = '39156-5'
      AND o.units = 'kg/m2'
      AND CAST(o.date AS DATE) <= a.as_of
      AND p.birthdate + INTERVAL '18 years' <= a.as_of
      AND (p.deathdate IS NULL OR p.deathdate > a.as_of)
),
latest_bmi AS (
    SELECT bmi
    FROM adult_bmi
    WHERE ISFINITE(bmi)
    QUALIFY ROW_NUMBER() OVER (
        PARTITION BY patient ORDER BY recorded_at DESC, bmi DESC
    ) = 1
)
SELECT COUNT(*) AS patient_count, ROUND(AVG(bmi), 2) AS mean_latest_bmi
FROM latest_bmi;
