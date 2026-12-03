import os
from pathlib import Path

from dotenv import load_dotenv

DISCLAIMER = "Synthetic patient data. This project does not provide medical advice."


def load_environment() -> None:
    load_dotenv(Path.cwd() / ".env", override=False)


def demo_enabled(requested: bool = False) -> bool:
    return requested or os.getenv("CLINICALQUERY_DEMO", "").lower() in {"1", "true"}


def _rate(variable: str) -> float | None:
    value = os.getenv(variable)
    return float(value) if value else None


def agent_settings(db: Path | None = None, *, demo: bool = False):
    from clinicalquery.agent import AgentSettings

    defaults = AgentSettings()
    provider = os.getenv("CLINICALQUERY_MODEL_PROVIDER", "gemini").lower()
    if provider not in {"gemini", "ollama"}:
        raise ValueError("Set CLINICALQUERY_MODEL_PROVIDER to gemini or ollama.")
    default_model = "qwen3:8b" if provider == "ollama" else defaults.model_name
    database = db or Path(os.getenv("CLINICALQUERY_DB", str(defaults.db_path)))
    return AgentSettings(
        db_path=database,
        actions_db_path=Path(
            os.getenv("CLINICALQUERY_ACTIONS_DB", str(defaults.actions_db_path))
            if not demo
            else database.parent / "demo-actions.duckdb"
        ),
        checkpoint_path=Path(
            os.getenv("CLINICALQUERY_CHECKPOINTS", str(defaults.checkpoint_path))
            if not demo
            else database.parent / "demo-checkpoints.sqlite"
        ),
        model_name="scripted-demo" if demo else os.getenv("CLINICALQUERY_MODEL") or default_model,
        model_provider=provider,
        mcp_url=os.getenv("CLINICALQUERY_MCP_URL") or None,
        max_steps=int(os.getenv("CLINICALQUERY_MAX_STEPS", str(defaults.max_steps))),
        input_cost_per_million=_rate("CLINICALQUERY_INPUT_USD_PER_MILLION"),
        output_cost_per_million=_rate("CLINICALQUERY_OUTPUT_USD_PER_MILLION"),
    )
