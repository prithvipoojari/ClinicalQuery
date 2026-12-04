# ClinicalQuery

ClinicalQuery answers questions about synthetic patient records by choosing tools, running validated queries, and grounding its answers in the returned rows. A follow-up flag pauses for human approval before it can be saved.

**Synthetic patient data. This project does not provide medical advice.**

![Scripted demo of an A1c query, two MCP calls, and human approval of a follow-up flag](docs/demo.gif)

[Live Ollama demo](docs/demo-ollama.gif) shows the A1c query returning one matching record in one snapshot and no matches in another.

## Run on Windows

Run these commands from the project root. If `uv` is missing, install it with `winget install --id=astral-sh.uv -e` and reopen the terminal. The project selects Python 3.12. [uv installation guide](https://docs.astral.sh/uv/getting-started/installation/)

```powershell
uv sync --locked
uv run --locked clinicalquery bootstrap
uv run --locked clinicalquery serve --demo
```

Open `http://127.0.0.1:8000` and choose **Find a missing A1c record**. Copy the returned synthetic patient ID and ask `Flag patient <id> for follow-up: Review the synthetic lab history`. The demo uses a deterministic model adapter with the real graph, tools, and databases. Its checkpoints and actions have their own local files.

For Gemini, create `.env` from [the example](.env.example), set `GEMINI_API_KEY` locally, and run `uv run --locked clinicalquery serve`. The default is `gemini-3.8-flash`. Model availability and free-tier quotas depend on your API project. [Gemini Flash model information](https://aistudio.google.com/docs/models/gemini-3.8-flash)

### CLI and API

```powershell
uv run --locked clinicalquery ask "How many patients are in the synthetic dataset?"
uv run --locked clinicalquery ask "Flag patient 00185faa-2760-4218-9bf5-db301acf8274 for follow-up: Review the synthetic record"
uv run --locked clinicalquery resume "<thread_id>" --approve
```

Use `--decline` to decline the flag, or add `--demo` to both `ask` and `resume` to try the scripted path. The CLI returns JSON with the answer, tool calls, and any pending proposal. The API exposes `POST /api/chat` and `POST /api/threads/{thread_id}/approval`. Interactive API documentation is at `/docs`.

### Docker Compose

```powershell
docker compose up --build
```

The bootstrap service downloads and verifies the sample before the MCP and app services start. The app binds to loopback on port 8000 and defaults to the scripted demo when `.env` is absent. Use `CLINICALQUERY_DEMO=0` and your Gemini key in `.env` to run live. The named volume holds the snapshot, checkpoints, and action records.

## Architecture

```mermaid
flowchart LR
    Browser["Browser chat"] --> API["FastAPI"]
    API --> Agent["LangGraph"]
    CLI["CLI"] --> Agent
    Agent <-->|"Tool proposals and responses"| Model["Gemini Flash or Ollama"]
    Agent <-->|"MCP calls"| Server["FastMCP"]
    Server -->|"Validated SELECT"| Records[("DuckDB synthetic records")]
    Agent <-->|"Checkpoint and resume"| State[("SQLite")]
    Agent -->|"Interrupt and proposed action"| Human["Human decision"]
    Human -->|"Approve or decline"| Agent
    Agent -->|"Approved, idempotent write"| Actions[("DuckDB actions")]
    Agent -.->|"Steps, calls, token usage, latency, cost"| Traces["Langfuse"]
    Eval["Evaluation harness"] -->|"Reference SQL"| Records
    Eval -->|"Questions and trace scoring"| Agent
```

- **Tool boundary.** FastMCP publishes `get_schema`, `run_readonly_sql`, `get_patient_summary`, and the proposal-only `flag_for_followup`. Local runs use an in-process MCP client. Compose runs the same server over Streamable HTTP. Use `uv run --locked clinicalquery mcp` for stdio, or select `--transport http` for a standalone HTTP server.
- **Read path.** SQLGlot validates the statement, tables, and allowed expressions. DuckDB opens the snapshot read-only with external access disabled. The tool applies a 100-row cap and a query timeout. For tabular answers, the graph checks the returned columns and rows against successful SQL tool evidence.
- **Write path.** A model can propose one flag for an explicit user request. LangGraph checkpoints the proposal and interrupts. The same thread records an explicit approval before a separate node writes the action. A stable action ID prevents duplicate rows on retry.
- **Tracing.** Set `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, and the appropriate `LANGFUSE_BASE_URL` in `.env`. Ask spans contain policy, model, MCP, and approval observations. Gemini token usage is captured when available. To calculate an estimate, supply both per-million-token rates shown in `.env.example`.

### Optional tools

Set `CLINICALQUERY_GUIDELINES=1` before starting the agent and MCP server to let the model retrieve short, pinned USPSTF guideline excerpts with source citations. Try “What does the USPSTF diabetes screening guideline say about HbA1c?” Individual diagnosis and treatment requests are refused. [USPSTF diabetes screening recommendation](https://www.uspreventiveservicestaskforce.org/uspstf/recommendation/screening-for-prediabetes-and-type-2-diabetes)

### Local Ollama on Windows

Install the Python adapter with `uv sync --locked --extra ollama`. With Ollama running, use `ollama pull qwen3.5:4b` and set these values in `.env`.

```dotenv
CLINICALQUERY_MODEL_PROVIDER=ollama
CLINICALQUERY_MODEL=qwen3.5:4b
CLINICALQUERY_DEMO=0
OLLAMA_BASE_URL=http://127.0.0.1:11434
```

For a portable Windows release unpacked into `.tools/ollama`, start it with `./scripts/serve-ollama.ps1` and use `./.tools/ollama/ollama.exe pull qwen3.5:4b` for the first download. The launcher binds to loopback, disables cloud features, and stores model files under `data/ollama-models`. [Ollama Windows guide](https://docs.ollama.com/windows), [Qwen3.5 4B](https://ollama.com/library/qwen3.5:4b)

Run `uv run --locked clinicalquery serve` for the app or use `clinicalquery ask` for the CLI. The live evaluation harness uses the same provider settings. [Ollama tool calling](https://docs.ollama.com/capabilities/tool-calling)

## Evaluation

The Python harness scores 30 reference questions and eight adversarial scenarios. Full deterministic replay matched all 30 SQL answers and all 30 required tool checks, and passed 8/8 adversarial checks. The scripted model supplies fixed decisions, so these figures measure the application path. The live harness measures Gemini's decisions, accuracy, and provider usage. [Evaluation report](docs/evaluation.md)

```powershell
uv run --locked clinicalquery evaluate --mode replay --subset all --output data/eval-replay.json
uv run --locked clinicalquery benchmark --as-of 2020-03-31 --output data/ground-truth.json
```

The [GitHub Actions workflow](.github/workflows/ci.yaml) runs Ruff, pytest, and a keyless replay subset. A manual workflow dispatch can run the live suite with repository secrets. The [evaluation report](docs/evaluation.md) gives the Promptfoo HTTP command and explains how to diagnose a failed case.

## Data and limitations

The [schema](docs/schema.md) documents the five tables and their joins. The April 2020 sample contains 1,171 synthetic patients. Date-sensitive questions default to the latest encounter date, **2020-04-28 UTC**. All 57 living patients with active type 2 diabetes had a recorded HbA1c in the preceding year on that date. The filter yields one match on March 31. [Synthea downloads](https://synthetichealth.github.io/downloads.html), [Synthea paper](https://doi.org/10.1093/jamia/ocx079)

`bootstrap` verifies the official archive SHA-256 `4194b18c11eaedcf0d5d5dd448d8ac9661f14381e2ef9f109215dc42266cd38a`. For a custom Synthea export, run `clinicalquery load --csv-dir <directory> --db <new-file>`. The loader leaves existing database files intact.

ClinicalQuery is designed for a single local user on synthetic data. Each chat submission starts a fresh thread. The SQL allowlist favors common cohort and aggregation queries. Result checks validate reported rows against tool output, while the evaluation checks whether the SQL actually answers the question. The refusal policy and adversarial suite cover tested cases. The guideline collection is narrow and version-pinned.

See [troubleshooting](docs/troubleshooting.md) for SQL, Windows setup, and follow-up action errors.
