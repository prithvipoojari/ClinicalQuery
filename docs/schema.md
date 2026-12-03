# ClinicalQuery data schema

The loader imports a projection of the April 2020 Synthea sample into five DuckDB tables. The input files use the same names as the tables. Column names are lowercase and codes, identifiers, descriptions, and labels use `VARCHAR`. The import excludes the source's address, document identifiers, billing fields, and other columns outside the current questions and patient summaries. [Synthea CSV data dictionary](https://github.com/synthetichealth/synthea/wiki/CSV-File-Data-Dictionary)

| Table | Rows in sample | `VARCHAR` columns | Date and timestamp columns |
| --- | ---: | --- | --- |
| `patients` | 1,171 | `id`, `first`, `last`, `gender` | `birthdate`, `deathdate` as `DATE` |
| `encounters` | 53,346 | `id`, `patient`, `encounterclass`, `code`, `description`, `reasoncode`, `reasondescription` | `start`, `stop` as `TIMESTAMPTZ` |
| `conditions` | 8,376 | `patient`, `encounter`, `code`, `description` | `start`, `stop` as `TIMESTAMPTZ` |
| `observations` | 299,697 | `patient`, `encounter`, `code`, `description`, `value`, `units`, `type` | `date` as `TIMESTAMPTZ` |
| `medications` | 42,989 | `patient`, `encounter`, `code`, `description`, `reasoncode`, `reasondescription` | `start`, `stop` as `TIMESTAMPTZ` |

- **Patient joins** use `patients.id = <event_table>.patient`. Patients can have many events. Count distinct patient IDs or use `EXISTS` when the question asks whether a patient has a record.
- **Encounter joins** use `encounters.id = <event_table>.encounter` for conditions, observations, and medications. The loader verifies that each populated encounter reference belongs to the event's patient. In the sample, 30,363 observations have no encounter reference, so patient-level lab queries join by patient ID.
- **Dates** use UTC for loading and querying. A condition's source date becomes midnight UTC for storage and retains day-level precision. Empty dates import as `NULL`. Benchmark queries state their window boundaries and exclude later records from time-specific calculations.
- **Observation values** can contain numbers or text. For a numeric aggregate such as BMI, filter by the requested code and units, then use `TRY_CAST` to handle values that cannot be parsed as numbers.

## Diabetes and HbA1c benchmark

A patient is in the benchmark cohort if their birth date is on or before the reference date, they have no death date on or before that date, and they have a type 2 diabetes record with code `44054006`. That condition must start on or before the date and have a blank stop date or stop after the date. The benchmark looks for HbA1c observations using code `4548-4` in the one-year window, including the start and end dates. For patients without a matching observation in the window, the result includes their latest earlier observation date when one exists. The report is a record lookup on the synthetic dataset. [Synthea wellness encounter module](https://github.com/synthetichealth/synthea/blob/master/src/main/resources/modules/wellness_encounters.json), [LOINC HbA1c code](https://loinc.org/4548-4)
