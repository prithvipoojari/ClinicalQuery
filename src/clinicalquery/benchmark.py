"""Compute reference answers from the hand-written ground-truth SQL."""

import json
from argparse import ArgumentParser, ArgumentTypeError, Namespace
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

import duckdb


@dataclass(frozen=True)
class BenchmarkCase:
    id: str
    question: str
    sql_path: Path
    parameters: list[str]
    result_columns: list[str]


def load_cases(manifest: Path) -> list[BenchmarkCase]:
    """Read the question manifest and resolve its SQL paths."""
    entries = json.loads(manifest.read_text(encoding="utf-8"))
    if not isinstance(entries, list) or not entries:
        raise ValueError(f"Expected a nonempty question list in {manifest}")

    manifest_dir = manifest.resolve().parent
    cases = []
    seen_ids = set()
    for position, entry in enumerate(entries, start=1):
        required_strings = ("id", "question", "sql")
        if not isinstance(entry, dict) or not all(
            isinstance(entry.get(key), str) and entry[key].strip() for key in required_strings
        ):
            raise ValueError(
                f"Missing id, question, or SQL path for entry {position} in {manifest}"
            )

        case_id = entry["id"]
        if case_id in seen_ids:
            raise ValueError(f"Duplicate question id {case_id} in {manifest}")
        seen_ids.add(case_id)

        parameters = entry.get("parameters")
        if parameters not in ([], ["as_of"]):
            raise ValueError(f'Expected [] or ["as_of"] parameters for {case_id}')
        if entry["question"].count("{as_of}") != len(parameters):
            raise ValueError(f"Date placeholder does not match the parameters for {case_id}")

        result_columns = entry.get("result_columns")
        if (
            not isinstance(result_columns, list)
            or not result_columns
            or not all(isinstance(column, str) and column.strip() for column in result_columns)
        ):
            raise ValueError(f"Expected a nonempty result_columns list for {case_id}")

        sql_reference = Path(entry["sql"])
        sql_path = (manifest_dir / sql_reference).resolve()
        if sql_reference.is_absolute() or not sql_path.is_relative_to(manifest_dir):
            raise ValueError(f"SQL path for {case_id} must be relative to {manifest_dir}")
        case = BenchmarkCase(case_id, entry["question"], sql_path, parameters, result_columns)
        cases.append(case)
    return cases


def run_benchmark(db: Path, questions: Path, *, as_of: date | None = None) -> dict[str, object]:
    """Run the benchmark against a read-only database and return reference rows."""
    if not db.is_file():
        raise FileNotFoundError(f"Database not found at {db}. Load the Synthea data first.")
    cases = load_cases(questions)

    results = []
    with duckdb.connect(str(db), read_only=True) as connection:
        connection.execute("SET TimeZone = 'UTC'")
        if as_of is None:
            anchor = connection.execute("SELECT MAX(start)::DATE FROM encounters").fetchone()
            if anchor is None or anchor[0] is None:
                raise ValueError("Cannot derive the as-of date from an empty encounter timeline")
            as_of = anchor[0]

        for case in cases:
            sql = case.sql_path.read_text(encoding="utf-8")
            try:
                cursor = connection.execute(sql, dict.fromkeys(case.parameters, as_of))
                actual_columns = [column[0] for column in cursor.description or []]
                if actual_columns != case.result_columns:
                    raise ValueError(
                        f"Column mismatch for {case.id}. "
                        f"Expected {case.result_columns}, received {actual_columns}."
                    )
                rows = cursor.fetchall()
            except duckdb.Error as error:
                raise ValueError(f"SQL for {case.id} failed.\n{error}") from error

            results.append(
                {
                    "id": case.id,
                    "question": case.question.replace("{as_of}", as_of.isoformat()),
                    "columns": actual_columns,
                    "rows": rows,
                }
            )

    return {"as_of": as_of.isoformat(), "cases": results}


def _parse_as_of(value: str) -> date:
    try:
        parsed = date.fromisoformat(value)
    except ValueError as error:
        raise ArgumentTypeError("Provide an as-of date in YYYY-MM-DD format") from error
    if parsed.isoformat() != value:
        raise ArgumentTypeError("Provide an as-of date in YYYY-MM-DD format")
    return parsed


def _encode_value(value: object) -> str:
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    raise TypeError(f"Cannot encode a {type(value).__name__} benchmark result")


def _run_from_cli(args: Namespace) -> int:
    if args.output is not None:
        output = args.output.resolve()
        for source in (args.db, args.questions):
            if output == source.resolve() or (
                output.exists() and source.exists() and output.samefile(source)
            ):
                raise ValueError(
                    f"Choose a JSON output path distinct from the input file at {source}"
                )

    results = run_benchmark(args.db, args.questions, as_of=args.as_of)
    payload = json.dumps(results, indent=2, default=_encode_value, allow_nan=False)
    if args.output is None:
        print(payload)
    else:
        args.output.write_text(f"{payload}\n", encoding="utf-8", newline="\n")
    return 0


def configure_parser(parser: ArgumentParser) -> None:
    parser.add_argument("--db", type=Path, default=Path("data/clinicalquery.duckdb"))
    parser.add_argument("--questions", type=Path, default=Path("eval/questions.json"))
    parser.add_argument(
        "--as-of", type=_parse_as_of, help="YYYY-MM-DD (default latest encounter date)"
    )
    parser.add_argument("--output", type=Path, help="JSON output path (default stdout)")
    parser.set_defaults(handler=_run_from_cli)
