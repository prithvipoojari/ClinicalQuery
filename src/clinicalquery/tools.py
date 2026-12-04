"""Read tools and the application-owned write for an approved follow-up."""

from contextlib import contextmanager
from datetime import date
from decimal import Decimal
from math import isfinite
from pathlib import Path
from threading import Lock, Timer

import duckdb
from sqlglot import exp, parse
from sqlglot.errors import ErrorLevel, SqlglotError
from sqlglot.optimizer.scope import traverse_scope

from clinicalquery.data import TABLE_COLUMNS

MAX_QUERY_LENGTH = 12_000
MAX_ROWS = 100
QUERY_TIMEOUT = 5
_TABLE_DESCRIPTIONS = {
    "patients": "Synthetic patient demographics and birth and death dates",
    "encounters": "Healthcare visits, encounter types, and dates",
    "conditions": "Recorded conditions and diagnoses",
    "observations": "Lab results, vital signs, and other measurements",
    "medications": "Medication records and start and stop dates",
}
_WRITE_LOCK = Lock()
_SELECT_TYPES = (exp.Select, exp.Union, exp.Intersect, exp.Except)
_TEMPLATE_LITERALS = frozenset({"lab_code", "condition_code", "yyyy-mm-dd"})
_FUNCTIONS = frozenset(
    [
        "ABS",
        "AGE",
        "AND",
        "ANY_VALUE",
        "AVG",
        "BOOL_AND",
        "BOOL_OR",
        "CASE",
        "CAST",
        "CEIL",
        "COALESCE",
        "CONCAT",
        "COUNT",
        "CURRENT_DATE",
        "CURRENT_TIMESTAMP",
        "DATE",
        "DATE_ADD",
        "DATE_DIFF",
        "DATE_PART",
        "DATE_SUB",
        "DATE_TRUNC",
        "DATEDIFF",
        "DENSE_RANK",
        "EXISTS",
        "EXTRACT",
        "FIRST",
        "FIRST_VALUE",
        "FLOOR",
        "IF",
        "ISFINITE",
        "LAG",
        "LAST",
        "LAST_VALUE",
        "LEAD",
        "LEFT",
        "LENGTH",
        "LOWER",
        "LPAD",
        "LTRIM",
        "MAX",
        "MEDIAN",
        "MIN",
        "NULLIF",
        "OR",
        "RANK",
        "REPLACE",
        "RIGHT",
        "ROUND",
        "ROW_NUMBER",
        "RPAD",
        "RTRIM",
        "STRFTIME",
        "STR_TO_TIME",
        "SUBSTRING",
        "SUM",
        "TIMESTAMP",
        "TIMESTAMP_TRUNC",
        "TIME_TO_STR",
        "TRIM",
        "TRY_CAST",
        "UPPER",
    ]
)


class ToolInputError(ValueError):
    """An expected error safe to relay to the model."""


def validate_sql(sql: str) -> str:
    """Accept one SELECT over the data tables, then set a bounded row limit."""
    if not sql.strip() or len(sql) > MAX_QUERY_LENGTH:
        raise ToolInputError(f"SQL must contain between 1 and {MAX_QUERY_LENGTH} characters.")
    try:
        statements = [
            statement
            for statement in parse(sql, read="duckdb", error_level=ErrorLevel.RAISE)
            if statement is not None and not isinstance(statement, exp.Semicolon)
        ]
        if len(statements) != 1 or not isinstance(statements[0], _SELECT_TYPES):
            raise ToolInputError("Provide exactly one SELECT query.")

        query = statements[0]
        _validate_sources(query)
        _validate_expressions(query)
        limit = query.args.get("limit")
        if limit is not None:
            row_count = limit.expression
            if (
                not isinstance(limit, exp.Limit)
                or not isinstance(row_count, exp.Literal)
                or not row_count.is_int
                or row_count.to_py() < 0
                or limit.args.get("limit_options")
            ):
                raise ToolInputError("LIMIT must be a non-negative integer.")
            if row_count.to_py() <= MAX_ROWS:
                return query.sql(
                    dialect="duckdb", unsupported_level=ErrorLevel.RAISE, comments=False
                )

        # Fetch one extra row so callers know when output was capped.
        return query.limit(MAX_ROWS + 1, copy=False).sql(
            dialect="duckdb", unsupported_level=ErrorLevel.RAISE, comments=False
        )
    except (SqlglotError, RecursionError) as error:
        raise ToolInputError("SQL could not be parsed as a supported DuckDB SELECT.") from error


def _validate_sources(query: exp.Expression) -> None:
    scoped_tables = set()
    for scope in traverse_scope(query):
        cte_names = {name.casefold() for name in scope.cte_sources}
        for table in scope.tables:
            scoped_tables.add(id(table))
            is_cte = table.name.casefold() in cte_names
            if (
                not isinstance(table.this, exp.Identifier)
                or table.db
                or table.catalog
                or (not is_cte and table.name.casefold() not in TABLE_COLUMNS)
            ):
                raise ToolInputError("Query only the unqualified tables listed by get_schema.")
    if any(id(table) not in scoped_tables for table in query.find_all(exp.Table)):
        raise ToolInputError("Query only the unqualified tables listed by get_schema.")


def _validate_expressions(query: exp.Expression) -> None:
    unsupported = (
        exp.Command,
        exp.DDL,
        exp.DML,
        exp.Into,
        exp.Lateral,
        exp.Parameter,
        exp.Placeholder,
        exp.TableSample,
        exp.UDTF,
        exp.Values,
    )
    for node in query.walk():
        if (
            isinstance(node, exp.Literal)
            and node.is_string
            and node.this.casefold() in _TEMPLATE_LITERALS
        ):
            raise ToolInputError(
                "Replace SQL template placeholders with the requested date or actual codes. "
                "For HbA1c use '4548-4' and for type 2 diabetes use '44054006'."
            )
        if isinstance(node, unsupported) or (
            isinstance(node, exp.With) and node.args.get("recursive")
        ):
            raise ToolInputError("This statement contains unsupported SELECT syntax.")
        if isinstance(node, exp.Func):
            name = node.name.upper() if isinstance(node, exp.Anonymous) else node.sql_name()
            if name not in _FUNCTIONS:
                raise ToolInputError("Query contains a function outside the SQL allowlist.")


@contextmanager
def _read_connection(database: Path):
    if not database.is_file():
        raise ToolInputError("Records database is missing. Run the Synthea load command first.")
    with duckdb.connect(
        str(database),
        read_only=True,
        config={
            "enable_external_access": "false",
            "autoinstall_known_extensions": "false",
            "autoload_known_extensions": "false",
            "memory_limit": "256MB",
            "temp_directory": "",
            "threads": "2",
        },
    ) as connection:
        connection.execute("SET TimeZone = 'UTC'")
        yield connection


def _json_value(value):
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, float) and not isfinite(value):
        return None
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _json_value(item) for key, item in value.items()}
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return str(value)


def get_schema(database: Path, *, overview: bool = False) -> dict:
    with _read_connection(database) as connection:
        (as_of,) = connection.execute("SELECT MAX(start)::DATE FROM encounters").fetchone()
        if overview:
            rows = []
            for table, description in _TABLE_DESCRIPTIONS.items():
                (count,) = connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
                rows.append([table, description, count])
            return {
                "as_of_date": _json_value(as_of),
                "overview": {"columns": ["table", "contains", "records"], "rows": rows},
            }
    return {
        "tables": TABLE_COLUMNS,
        "as_of_date": _json_value(as_of),
        "timezone": "UTC",
        "max_rows": MAX_ROWS,
        "joins": [
            (
                "Join patients.id to encounters.patient, conditions.patient, "
                "observations.patient, or medications.patient."
            ),
            (
                "For an encounter-specific observation, condition, or medication, "
                "join both its encounter ID and patient ID to encounters. "
                "Some observations have a NULL encounter but still belong to a patient."
            ),
        ],
        "notes": [
            "Treat the snapshot date as today for relative questions unless a date is provided.",
            (
                "Active conditions and medications started by the date and have no stop date "
                "or stop after that date. A living patient's death date is NULL or after the date."
            ),
            "Conditions use SNOMED CT, observation codes include LOINC, and medications use RxNorm.",
            (
                "The condition code for type 2 diabetes is 44054006. "
                "The observation codes for HbA1c and BMI are 4548-4 and 39156-5."
            ),
            "Observation value is text. Filter by code and unit and use TRY_CAST for numbers.",
        ],
    }


def run_readonly_sql(database: Path, sql: str) -> dict:
    validated = validate_sql(sql)
    with _read_connection(database) as connection:
        timer = Timer(QUERY_TIMEOUT, connection.interrupt)
        timer.start()
        try:
            statements = connection.extract_statements(validated)
            if len(statements) != 1 or statements[0].type != duckdb.StatementType.SELECT:
                raise ToolInputError("DuckDB must parse the query as a single SELECT.")
            cursor = connection.execute(statements[0])
            columns = [column[0] for column in cursor.description]
            rows = cursor.fetchmany(MAX_ROWS + 1)
        except duckdb.InterruptException as error:
            raise ToolInputError("SQL ran too long. Use a narrower query.") from error
        except duckdb.Error as error:
            if isinstance(error, duckdb.BinderException) and "must appear in the GROUP BY" in str(
                error
            ):
                raise ToolInputError(
                    "DuckDB requires GROUP BY for non-aggregated selected columns. "
                    "For one maximum date per patient, group by patient in a separate CTE."
                ) from error
            raise ToolInputError(
                "DuckDB could not execute that SELECT. Check tables, columns, and types."
            ) from error
        finally:
            timer.cancel()
            timer.join()

    return {
        "columns": columns,
        "rows": [_json_value(row) for row in rows[:MAX_ROWS]],
        "row_count": min(len(rows), MAX_ROWS),
        "truncated": len(rows) > MAX_ROWS,
    }


def _query_dicts(connection, sql: str, params: list) -> list[dict]:
    cursor = connection.execute(sql, params)
    columns = [column[0] for column in cursor.description]
    return [dict(zip(columns, _json_value(row), strict=True)) for row in cursor.fetchall()]


def _require_text(value: str, field: str, max_length: int) -> None:
    if not isinstance(value, str) or not value.strip() or len(value) > max_length:
        raise ToolInputError(f"{field} must be nonempty text up to {max_length} characters.")


def get_patient_summary(database: Path, patient_id: str) -> dict:
    _require_text(patient_id, "patient_id", 100)
    with _read_connection(database) as connection:
        patients = _query_dicts(connection, "SELECT * FROM patients WHERE id = ?", [patient_id])
        if not patients:
            return {"found": False, "patient_id": patient_id}

        conditions = _query_dicts(
            connection,
            """
            SELECT code, description, start::DATE AS start_date, stop::DATE AS stop_date
            FROM conditions WHERE patient = ?
            ORDER BY start DESC, code, stop DESC, encounter
            LIMIT 21
            """,
            [patient_id],
        )
        medications = _query_dicts(
            connection,
            """
            SELECT code, description, start::DATE AS start_date, stop::DATE AS stop_date
            FROM medications WHERE patient = ?
            ORDER BY start DESC, code, stop DESC, encounter
            LIMIT 21
            """,
            [patient_id],
        )
        encounters = _query_dicts(
            connection,
            """
            SELECT id, start, stop, encounterclass, description
            FROM encounters WHERE patient = ?
            ORDER BY start DESC, id
            LIMIT 5
            """,
            [patient_id],
        )
    return {
        "found": True,
        "patient_id": patient_id,
        "patient": patients[0],
        "conditions": conditions[:20],
        "medications": medications[:20],
        "recent_encounters": encounters,
        "conditions_truncated": len(conditions) > 20,
        "medications_truncated": len(medications) > 20,
    }


def propose_followup(database: Path, patient_id: str, reason: str) -> dict:
    _require_text(patient_id, "patient_id", 100)
    _require_text(reason, "reason", 500)
    with _read_connection(database) as connection:
        patient = connection.execute("SELECT 1 FROM patients WHERE id = ?", [patient_id]).fetchone()
    if patient is None:
        raise ToolInputError(
            "Unknown synthetic patient ID. Find the exact ID before requesting a flag."
        )
    return {"status": "approval_required", "patient_id": patient_id, "reason": reason}


def write_followup(actions_db: Path, action_id: str, patient_id: str, reason: str) -> dict:
    """Persist an approved action. This function is called only by the app."""
    _require_text(action_id, "action_id", 128)
    _require_text(patient_id, "patient_id", 100)
    _require_text(reason, "reason", 500)
    with _WRITE_LOCK:
        actions_db.parent.mkdir(parents=True, exist_ok=True)
        with duckdb.connect(str(actions_db)) as connection:
            connection.execute("SET TimeZone = 'UTC'")
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS actions (
                    action_id VARCHAR PRIMARY KEY,
                    patient_id VARCHAR NOT NULL,
                    reason VARCHAR NOT NULL,
                    approved_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            inserted = connection.execute(
                """
                INSERT INTO actions (action_id, patient_id, reason) VALUES (?, ?, ?)
                ON CONFLICT DO NOTHING RETURNING action_id
                """,
                [action_id, patient_id, reason],
            ).fetchone()
            rows = _query_dicts(
                connection, "SELECT * FROM actions WHERE action_id = ?", [action_id]
            )
    action = rows[0]
    if action["patient_id"] != patient_id or action["reason"] != reason:
        raise ToolInputError("This approval ID is already used by a different request.")
    return {"status": "approved", **action, "created": inserted is not None}
