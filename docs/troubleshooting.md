# Troubleshooting

## Data and SQL

- If a patient-level lab query misses results, join by patient ID. The Synthea sample contains observations without an encounter ID.
- If a date-window query returns no rows, verify the cohort and date against the [ground-truth queries](../eval/questions.json). An empty result can be correct.
- If a query selects a patient ID alongside an aggregate such as `MAX()`, group by patient ID or compute the aggregate in a separate CTE. For a missing-test cohort, preserve patients without a matching lab row.

## Windows setup

- If Python cannot resolve UTC for DuckDB timestamps, run `uv sync --locked` to install the pinned `tzdata` dependency.
- Use the [portable Ollama launcher](../scripts/serve-ollama.ps1) to bind a local model server to loopback. A cold model load can take longer than a warmed request.
- If Promptfoo cannot write its SQLite database, set `PROMPTFOO_CONFIG_DIR` to a writable directory. The [evaluation guide](evaluation.md#run-the-http-checks-with-promptfoo) uses `data/promptfoo`.
- Docker Compose startup requires a running Docker engine.

## Follow-up actions

If a write fails after approval, retry the same decision on the same thread. The checkpoint stores the approval, and the action ID prevents a duplicate write.
