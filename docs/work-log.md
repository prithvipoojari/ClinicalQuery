# What broke and what I did next

## December 3, 2026 · Milestone 1

| What I observed | What I did next |
| --- | --- |
| The shell had Python 3.14 and no `uv` on its path. The sandbox blocked the initial requests to PyPI and the Synthea download host. | Retried those specific downloads with network approval. Installed `uv` under the workspace, selected Python 3.12, and generated `uv.lock`. |
| The archive is labeled “1K” and contains 1,171 patients. More than 30,000 observations have a blank encounter ID. | Recorded the observed counts, checked patient and encounter relationships, and used patient IDs for cohort questions where a lab can exist without a linked encounter. |
| The headline question returned zero rows at the latest encounter date. | Cross-checked the source CSVs and added an independent SQL coverage query. All 57 eligible patients had an HbA1c observation in the window. Ran an earlier snapshot to verify that the same query can also return a nonempty result. |
| Ruff picked up the interpreter and dependency cache inside the workspace. | Excluded the local tool and data directories and reran lint and formatting checks on the project. |
| Windows restricted access to the published database when the import staged it in a private temporary directory. | Staged the file directly under the destination directory so it inherits that directory's permissions. Rebuilt the database and checked that the normal workspace shell could query it. |

## December 3, 2026 · Agent, evaluation, and app

| What I observed | What I did next |
| --- | --- |
| DuckDB could query UTC dates on Windows, but converting timezone-aware timestamps to Python raised a missing IANA time zone error. | Added the `tzdata` dependency and reran patient summaries and approval writes with the locked environment. |
| A treatment request phrased as “which medication I should take” escaped the first policy pattern. | Added coverage for that phrasing and verified a refusal before any model or tool call. |
| A SQL probe reached the tool with a second, forbidden statement. | Verified that statement validation rejected it and that the record database hash stayed unchanged. |
| Promptfoo's default SQLite directory was unwritable in the sandbox, and the restricted Windows process could not resolve Node's account metadata. | Sent Promptfoo's state to `data/promptfoo` and reran the cached CLI against localhost. The eight HTTP assertions passed in scripted demo mode. |
| Gemini and Langfuse credentials were absent from the environment. | Ran replay through the real graph, MCP tools, and databases. Exercised token, cost, and trace propagation with a stub and kept live metrics pending. |
| A write can commit even if its acknowledgment is lost. | Checkpointed the approval before the write node and tested retry after a simulated post-commit failure. The retry resolves to the existing action ID. |
| The workspace had no Docker engine. | Validated the file with the official Compose CLI and exercised the same FastAPI and MCP components over local HTTP. Container startup still needs an engine. |

## December 3, 2026 · Local Ollama setup

| What I observed | What I did next |
| --- | --- |
| No Ollama service was listening on the machine, and the first portable archive transfer was interrupted. | Resumed the download, checked the official release SHA-256, and started the verified portable server on loopback. |
| ClinicalQuery was configured for Ollama while the model was still downloading. | Reran Ruff and all 23 pytest tests, followed by the full deterministic replay. All 30 SQL cases and eight adversarial cases passed. |
| The model transfer reset its network connection, and the first cold request exceeded the original model timeout. | Resumed the pull through Ollama. Measured an 85-second cold load and gave local model calls a 150-second deadline. |
| Qwen ran the correct SQL and answered in plain text. The graph expected a structured final response. | Added a regression test and an Ollama fallback that formats the last successful SQL result directly. The warmed HTTP smoke test returned 1,171 in 2.15 seconds. Ruff, all 24 pytest tests, and full replay passed. |
