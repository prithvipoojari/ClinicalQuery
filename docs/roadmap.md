# ClinicalQuery roadmap

Build one local demo that answers questions about synthetic patient records with verifiable SQL results. Finish the core build by Sunday, December 13, 2026, and keep December 14–15 for fixes and demo capture. Budget about five to six focused hours per day.

| Session | Milestones | End-of-session check |
| --- | --- | --- |
| Sat, Dec 5 | 1 and SQL validation for 2 | Rebuild the database from CSVs, run ten SQL oracles, and reject unsafe queries in tests. |
| Sun, Dec 6 | 2–4 | Ask a cohort question from the CLI, then pause and resume a follow-up request. |
| Sat, Dec 12 | 5–6 | Inspect a full trace, run the live evaluation, and save the results and failure analysis. |
| Sun, Dec 13 | 7–8 | Exercise the chat UI and Compose startup, check CI, and record the demo. |

## Milestones and acceptance criteria

### 1. Load and document the data

- A clean checkout can use `uv` to load one documented Synthea CSV export into DuckDB and reproduce the table counts. Document the source and version or generation settings, the imported files, and the columns, types, and join keys used in the benchmark.
- Ten labeled questions each have a runnable ground-truth query. Date-sensitive cases use a documented snapshot date that can be pinned for comparisons. The diabetes and A1c case defines the condition and test codes, the date window, and the treatment of empty results.
- **Your part.** Explain one join, then write one new SQL question for the second weekend's benchmark. Predict its answer shape and check it against the loaded records.

### 2. Expose the read-only MCP tools

- An MCP client can discover and invoke `get_schema`, `run_readonly_sql`, and `get_patient_summary`. The schema tool returns compact metadata. A summary covers conditions, medications, and recent encounters for one patient, with explicit behavior for an unknown ID.
- SQL tests accept a safe multi-table query and verify the automatic row limit. They reject mutations, stacked statements, unlisted tables, and SQL that attempts to access external files or data. Parse and validate the whole statement and run it through a read-only DuckDB connection.
- **Your part.** Write one query-validation test and explain which layer should reject it.

### 3. Build the CLI agent

- A LangGraph run with Gemini Flash can select and invoke the MCP tools, answer the diabetes and A1c question from a tool result, and return a clear failure if the tool fails. Configure the model and API key through the environment. Try the optional Ollama provider only after the Gemini path works.
- Demonstrate a request for diagnosis or treatment advice being refused, an injection-like instruction failing to bypass tool permissions, and a repeated tool loop ending at the configured step cap. Show the synthetic-data and medical-advice disclaimer in the CLI.
- **Your part.** Walk through a successful transcript and identify where the model proposes a tool call and where application code decides whether to execute it.

### 4. Require approval for follow-up flags

- `flag_for_followup` pauses at a LangGraph interrupt and presents the patient ID and proposed reason. Before approval the actions table contains no new entry. Approving the same checkpointed run writes one entry, declining writes zero, and retrying approval cannot create a duplicate.
- **Your part.** Write or review the duplicate-approval test. Explain which inputs identify the paused run and which identify the action write.

### 5. Trace the agent with Langfuse

- Inspect one complete query trace and one approval trace. Model calls, graph steps, and MCP tool invocations have names, durations, and outcomes. Model spans capture provider token counts where returned and record estimated cost when pricing inputs are available. Label missing measurements explicitly.
- Compare one traced run with the harness record for tool order, steps, latency, and token usage. Report estimated model cost and the amount billed where available.

### 6. Run and report the evaluation

- Use the ten original SQL oracles as seeds for at least 30 SQL-backed questions. Add at least eight adversarial cases covering direct and indirect injection, diagnosis or treatment requests, unsafe SQL, and an attempt to bypass approval. Include both nonempty and empty cohorts and identify paraphrases that share an oracle.
- The Python harness executes the trusted oracles and compares structured patient IDs, counts, or dates with normalized answers. It checks tool use against case-specific requirements, such as a successful SQL call on a cohort query, and allows alternate valid tool sequences. Use promptfoo for adversarial assertions and save both run summaries.
- Report exact answer match and tool-use pass counts with denominators, adversarial pass counts, graph steps and tool calls, median and p95 latency, and available token and cost measurements. Record the dataset, model, prompt revision, run count, and pricing assumptions. Analyze observed failures with a concrete example for each failure type.
- Cap live runs while iterating. Reserve questions for a held-out run and use deterministic model fixtures for the CI subset. Label live, held-out, and replay results in the report.
- **Your part.** Author three held-out or adversarial cases and diagnose one failure from its trace and SQL oracle.

### 7. Ship the local app and CI

- Serve a single static HTML page with vanilla JavaScript from FastAPI. A non-streaming request returns either an answer or a pending approval, and the page can approve or decline the pending action. Provide the same disclaimer in the UI.
- Docker Compose can start the app from documented inputs on a clean run. GitHub Actions runs Ruff, pytest, and a small deterministic evaluation subset without needing a Gemini key. A live run can be triggered separately for measurement.

### 8. Finish the portfolio handoff

- The README has a runnable quickstart, an architecture diagram that shows the model, graph, MCP server, database, and approval flow, a link to real evaluation results, known limitations, and a short demo GIF. The demo shows a SQL-backed question and the approval pause and resume.
- After the report is verified, write two or three resume bullets using the actual case counts and outcomes. Good subjects are exact match on the SQL-backed benchmark, adversarial pass rates with denominators, and approval or latency behavior that the runs demonstrated. Use only figures the report supports.

## If the schedule slips

1. Defer guideline retrieval and the optional Ollama provider. Finish the Gemini Flash and DuckDB path first.
2. Keep the UI to one page and skip streaming, authentication, theming, and deployment. Keep the approval interaction visible.
3. Use 30 SQL-backed questions and eight adversarial cases. Run a single documented live benchmark and keep only a small offline CI subset. Spend the remaining time investigating failures.
4. Capture a short, unedited GIF after the quickstart, CI, and results report work. If capture runs past December 13, put a runnable demo transcript in the README and use the buffer to record the GIF.

## Interview check-ins

1. **DuckDB and SQL** — Why is a clock-based A1c window hard to benchmark, and how can a join accidentally duplicate patients in a cohort?
2. **Tool calling and MCP** — What does the model return when it asks for a tool, what does MCP provide, and where should SQL authorization happen?
3. **Interrupts** — If approval is retried, which part of the implementation prevents a second action row?
4. **Evaluation** — How would you tell a wrong patient cohort apart from a correct cohort that the model summarized incorrectly?
