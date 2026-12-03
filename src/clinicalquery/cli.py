import argparse
import asyncio
import json
from pathlib import Path

import duckdb

from clinicalquery import benchmark
from clinicalquery.config import DISCLAIMER, agent_settings, demo_enabled, load_environment
from clinicalquery.data import load_synthea
from clinicalquery.sample import load_sample


def run_load(args: argparse.Namespace) -> int:
    counts = load_synthea(args.csv_dir, args.db)
    print(json.dumps({"database": str(args.db), "row_counts": counts}, indent=2))
    return 0


def run_bootstrap(args: argparse.Namespace) -> int:
    counts = load_sample(args.db)
    print(
        json.dumps({"database": str(args.db), "created": counts is not None, "row_counts": counts})
    )
    return 0


def run_mcp(args: argparse.Namespace) -> int:
    from clinicalquery.mcp_server import create_server

    database = agent_settings(args.db).db_path
    if not database.is_file():
        raise FileNotFoundError(f"Database missing at {database}. Run clinicalquery bootstrap.")
    server = create_server(database)
    if args.transport == "stdio":
        server.run(transport="stdio")
    else:
        server.run(transport="http", host=args.host, port=args.port)
    return 0


def _runtime(args: argparse.Namespace):
    from clinicalquery.demo import DemoModel

    demo = demo_enabled(args.demo)
    return agent_settings(args.db, demo=demo), DemoModel() if demo else None


async def _run_agent(args: argparse.Namespace) -> dict:
    from clinicalquery.agent import open_agent

    settings, model = _runtime(args)
    async with open_agent(
        settings, model=model, mode="demo" if model is not None else None
    ) as agent:
        if args.command == "resume":
            result = await agent.resume(args.thread_id, approved=args.approve)
        else:
            result = await agent.ask(args.question)
    return {**result, "mode": "demo" if model is not None else "live", "disclaimer": DISCLAIMER}


def run_agent(args: argparse.Namespace) -> int:
    from clinicalquery.agent import FollowupWriteError

    try:
        result = asyncio.run(_run_agent(args))
    except FollowupWriteError as error:
        raise ValueError(str(error)) from error
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return int(result["status"] == "error")


def run_api(args: argparse.Namespace) -> int:
    import uvicorn

    from clinicalquery.api import create_app

    settings, model = _runtime(args)
    app = create_app(settings, model=model, demo=model is not None)
    uvicorn.run(app, host=args.host, port=args.port)
    return 0


def _runtime_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--db", type=Path, help="DuckDB record database")
    parser.add_argument("--demo", action="store_true", help="Use the deterministic demo model")


def main() -> int:
    from clinicalquery import evaluation

    parser = argparse.ArgumentParser(prog="clinicalquery", description="Query synthetic records.")
    commands = parser.add_subparsers(dest="command", required=True)

    load = commands.add_parser("load", help="Build a new DuckDB database from Synthea CSVs.")
    load.add_argument(
        "--csv-dir", required=True, type=Path, help="Directory containing patients.csv."
    )
    load.add_argument("--db", type=Path, default=Path("data/clinicalquery.duckdb"))
    load.set_defaults(handler=run_load)

    bootstrap = commands.add_parser("bootstrap", help="Load the official Synthea sample.")
    bootstrap.add_argument("--db", type=Path, default=Path("data/clinicalquery.duckdb"))
    bootstrap.set_defaults(handler=run_bootstrap)

    benchmark_parser = commands.add_parser("benchmark", help="Run the ground-truth SQL queries.")
    benchmark.configure_parser(benchmark_parser)

    mcp = commands.add_parser("mcp", help="Serve the FastMCP tools over stdio or HTTP.")
    mcp.add_argument("--db", type=Path)
    mcp.add_argument("--transport", choices=["stdio", "http"], default="stdio")
    mcp.add_argument("--host", default="127.0.0.1")
    mcp.add_argument("--port", type=int, default=8001)
    mcp.set_defaults(handler=run_mcp)

    ask = commands.add_parser("ask", help="Run a question through the agent.")
    _runtime_options(ask)
    ask.add_argument("question")
    ask.set_defaults(handler=run_agent)

    resume = commands.add_parser("resume", help="Approve or decline a paused follow-up flag.")
    _runtime_options(resume)
    resume.add_argument("thread_id")
    decision = resume.add_mutually_exclusive_group(required=True)
    decision.add_argument("--approve", action="store_true")
    decision.add_argument("--decline", action="store_true")
    resume.set_defaults(handler=run_agent)

    api = commands.add_parser("serve", help="Run FastAPI and the local chat interface.")
    _runtime_options(api)
    api.add_argument("--host", default="127.0.0.1")
    api.add_argument("--port", type=int, default=8000)
    api.set_defaults(handler=run_api)

    evaluate = commands.add_parser("evaluate", help="Score the agent against SQL and safety cases.")
    evaluation.configure_parser(evaluate)

    args = parser.parse_args()
    load_environment()
    try:
        return args.handler(args)
    except (ValueError, OSError, duckdb.Error) as error:
        parser.exit(1, f"clinicalquery: {error}\n")
