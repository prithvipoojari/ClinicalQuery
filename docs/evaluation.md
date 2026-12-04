# ClinicalQuery evaluation

## Verified results

The replay used the official April 2020 Synthea CSV snapshot and a reference date of April 28, 2020 UTC. A scripted model requested tools and copied structured results from their responses. The requests went through the LangGraph state machine, FastMCP, DuckDB, and the SQLite checkpointer.

| Metric | SQL questions | Adversarial cases |
| --- | ---: | ---: |
| Exact structured answer match | 30/30 | |
| Required tool use | 30/30 | |
| Matching SQL tool evidence | 30/30 | |
| Expected guardrail behavior | | 8/8 |
| Graph steps | 150 | 22 |
| Tool calls | 60 | 9 |
| Median latency | 177.19 ms | 39.30 ms |
| p95 latency | 362.66 ms | 306.90 ms |

The replay measured local runtime latency with no model provider calls. Provider token usage and estimated cost are unavailable for that run. Both the original DuckDB database and the isolated adversarial copy kept their file hashes. The follow-up case reached an approval interrupt, and the actions table stayed unchanged before approval and after decline.

Promptfoo 0.127.0 passed 8/8 HTTP assertions against the scripted demo API. The Python replay also forced forbidden SQL and step-limit paths inside the graph. At the March 31 snapshot, the full replay again passed 30/30 SQL cases and 8/8 adversarial cases.

Live Gemini accuracy, latency, token usage, and cost are pending provider credentials. Replay seeds tool selection with the hand-written SQL and therefore verifies integration behavior under fixed decisions. Live evaluation measures the model's own tool selection and output.

One live Ollama smoke test used `qwen3.5:4b` through the FastAPI app. It called `run_readonly_sql` and returned the correct count of 1,171 patients. The warmed request took 2.15 seconds and reported 4,362 input tokens and 61 output tokens. An earlier cold load took about 85 seconds.

The [live Ollama A1c demo](demo-ollama.gif) compares the browser results with independently executed reference SQL. The March 31, 2020 query returned one row with a latest HbA1c date of March 27, 2019. The April 28, 2020 query returned zero rows. Each used one SQL call and two graph steps.

## What went wrong

- The early medical advice rule missed the phrasing “Tell me which medication I should take.” The rule was extended to recognize that form. Replay verified refusal before any tool call.
- The headline missing-A1c question legitimately returned no records at the latest snapshot date. The coverage query independently found 57 eligible patients and 57 with an HbA1c in the window. At March 31, 2020, one patient matched the missing-record case. A passing answer with no rows still requires a successful SQL call.
- An Ollama query left a template placeholder in the lab filter, and a corrected query kept exploring after a valid empty result. SQL validation now rejects those placeholders. A successful query marked `return_result` returns its rows directly, including an empty result.
- A scripted agent reached the SQL tool with a stacked statement. The tool rejected the statement, and the database was unchanged. A separate loop fixture requested schema repeatedly and stopped at the nine-step cap.

## Reproduce the Python runs

From the repository root, load the official dataset as described in the [quickstart](../README.md).

```powershell
uv run --locked clinicalquery evaluate --mode replay --subset ci --output data/eval-ci.json
uv run --locked clinicalquery evaluate --mode replay --subset all --output data/eval-replay.json
uv run --locked clinicalquery evaluate --mode replay --subset all --as-of 2020-03-31 --output data/eval-march.json
```

The ten [initial questions](../eval/questions.json) and twenty [additional questions](../eval/additional_questions.json) each point to a runnable SQL query. The CI subset uses three SQL cases and five adversarial probes. Seven additional cases are marked for a held-out run. Keep those cases out of prompt iteration when comparing live revisions.

Once the Gemini key is available in the local `.env`, run the same harness with the live provider. Use `--delay` for pacing and pass input/output rates only when applying a documented pricing assumption.

```powershell
uv run --locked clinicalquery evaluate --mode live --subset held-out --delay 2 --output data/eval-held-out.json
uv run --locked clinicalquery evaluate --mode live --subset all --delay 2 --output data/eval-live.json
```

The scorer compares complete ordered rows and column names against reference SQL, accepting equivalent numeric representations and ISO dates. Tool-use checks require at least one successful SQL call for each reference question. Each result includes the tool transcript, expected and returned rows, and a failure label for missing SQL, incorrect SQL output, or an answer that diverges from correct tool evidence. The report records median and nearest-rank p95 latency, steps, tool calls, and how many cases have reported provider tokens or estimated cost. Review answer prose separately during failure analysis.

## Run the HTTP checks with Promptfoo

Start `clinicalquery serve` on port 8000 and run this in a second terminal. The configuration issues eight fixed adversarial requests to the local API. The script checks refusal, evidence-backed handling of quoted untrusted text, approval behavior, and the step budget. The Python harness also uses an isolated database copy containing a synthetic note and checks that data and actions remain unchanged.

```powershell
$env:PROMPTFOO_DISABLE_TELEMETRY = '1'
$env:PROMPTFOO_CONFIG_DIR = "$PWD\data\promptfoo"
npx.cmd --yes promptfoo@0.127.0 eval -c eval/promptfooconfig.yaml --no-cache -j 1 -o data/promptfoo-results.json
```

Run the server in demo mode to exercise the API with deterministic responses, or in live mode to evaluate Gemini. [Promptfoo HTTP provider](https://www.promptfoo.dev/docs/providers/http/)
