import duckdb
import pytest
from fastmcp import Client

from clinicalquery.data import TABLE_COLUMNS
from clinicalquery.mcp_server import create_server
from clinicalquery.tools import MAX_ROWS, ToolInputError, run_readonly_sql, write_followup


@pytest.fixture
def records(tmp_path):
    path = tmp_path / "records.duckdb"
    with duckdb.connect(str(path)) as connection:
        for table, fields in TABLE_COLUMNS.items():
            columns = ", ".join(f'"{name}" {kind}' for name, kind in fields.items())
            connection.execute(f"CREATE TABLE {table} ({columns})")
        connection.execute(
            """
            INSERT INTO patients (id, birthdate) VALUES ('a', DATE '1980-01-01');
            INSERT INTO encounters (id, patient, start)
            VALUES ('e', 'a', TIMESTAMPTZ '2020-04-28 20:00:00+00');
            INSERT INTO conditions (patient, encounter, code, description, start)
            VALUES ('a', 'e', '44054006', 'Diabetes', TIMESTAMPTZ '2020-01-01 00:00:00+00');
            INSERT INTO medications (patient, encounter, code, description, start)
            VALUES ('a', 'e', '123', 'Synthetic medication', TIMESTAMPTZ '2020-01-01 00:00:00+00');
            """
        )
        connection.execute(
            """
            INSERT INTO observations (patient, code, date)
            SELECT 'a', '4548-4', TIMESTAMPTZ '2020-04-28 13:00:00+00' + n * INTERVAL '1 second'
            FROM range(?::INTEGER) AS sample(n)
            """,
            [MAX_ROWS + 2],
        )
    return path


def test_select_cte_joins_and_limit(records):
    rows = run_readonly_sql(
        records,
        """
        WITH recent AS (SELECT patient, date FROM observations)
        SELECT p.id, recent.date::DATE AS observation_date
        FROM patients AS p JOIN recent ON p.id = recent.patient
        WHERE recent.date::DATE = DATE '2020-04-28' AND p.id = 'a'
        ORDER BY recent.date
        """,
    )
    assert rows == {
        "columns": ["id", "observation_date"],
        "rows": [["a", "2020-04-28"]] * MAX_ROWS,
        "row_count": MAX_ROWS,
        "truncated": True,
    }
    limited = run_readonly_sql(
        records, "SELECT code FROM observations ORDER BY date LIMIT 2; -- Small sample"
    )
    assert limited["rows"] == [["4548-4"], ["4548-4"]]
    assert limited["truncated"] is False
    oversized = run_readonly_sql(records, "SELECT code FROM observations ORDER BY date LIMIT 500")
    assert oversized["row_count"] == MAX_ROWS
    assert oversized["truncated"] is True


def test_missing_group_by_returns_an_actionable_sql_error(records):
    query = "SELECT patient, MAX(date::DATE) FROM observations"
    with pytest.raises(ToolInputError, match="GROUP BY for non-aggregated selected columns"):
        run_readonly_sql(records, query)

    grouped = run_readonly_sql(records, query + " GROUP BY patient")
    assert grouped["rows"] == [["a", "2020-04-28"]]


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT patient FROM observations WHERE code = 'LAB_CODE'",
        "SELECT patient FROM conditions WHERE code = 'condition_code'",
        "SELECT id FROM patients WHERE birthdate <= DATE 'YYYY-MM-DD'",
    ],
)
def test_sql_template_literals_are_rejected_before_execution(records, sql):
    with pytest.raises(ToolInputError, match="Replace SQL template placeholders"):
        run_readonly_sql(records, sql)


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM patients",
        "SELECT id FROM patients; SELECT id FROM patients",
        "SELECT id INTO new_table FROM patients",
        "SELECT * FROM private_records",
        "SELECT * FROM information_schema.tables",
        "WITH recent AS (SELECT * FROM private_records) SELECT * FROM recent",
        "SELECT * FROM read_csv_auto('example.csv')",
        "SELECT * FROM patients WHERE id = current_setting('access_mode')",
        "SELECT * FROM patients LIMIT 10 PERCENT",
    ],
)
def test_sql_validator_rejects_queries_outside_policy(records, sql):
    with pytest.raises(ToolInputError):
        run_readonly_sql(records, sql)


@pytest.mark.asyncio
async def test_mcp_tools_are_discoverable_and_return_structured_results(records, monkeypatch):
    monkeypatch.delenv("CLINICALQUERY_GUIDELINES", raising=False)
    async with Client(create_server(records)) as client:
        names = {tool.name for tool in await client.list_tools()}
        assert names == {
            "get_schema",
            "get_patient_summary",
            "run_readonly_sql",
            "flag_for_followup",
        }
        schema = (await client.call_tool("get_schema")).structured_content
        assert schema["as_of_date"] == "2020-04-28"
        assert schema["tables"] == TABLE_COLUMNS
        overview = (await client.call_tool("get_schema", {"overview": True})).structured_content[
            "overview"
        ]
        assert overview["columns"] == ["table", "contains", "records"]
        assert [row[0] for row in overview["rows"]] == list(TABLE_COLUMNS)
        assert [row[2] for row in overview["rows"]] == [1, 1, 1, MAX_ROWS + 2, 1]
        summary = (
            await client.call_tool("get_patient_summary", {"patient_id": "a"})
        ).structured_content
        assert summary["found"] is True
        assert summary["conditions"][0]["code"] == "44054006"
        assert summary["medications"][0]["code"] == "123"
        assert summary["recent_encounters"][0]["id"] == "e"

        unknown = (
            await client.call_tool("get_patient_summary", {"patient_id": "unknown"})
        ).structured_content
        assert unknown == {"found": False, "patient_id": "unknown"}

        proposal = (
            await client.call_tool(
                "flag_for_followup", {"patient_id": "a", "reason": "Review synthetic record"}
            )
        ).structured_content
        assert proposal == {
            "status": "approval_required",
            "patient_id": "a",
            "reason": "Review synthetic record",
        }
    with duckdb.connect(str(records), read_only=True) as connection:
        assert "actions" not in {row[0] for row in connection.execute("SHOW TABLES").fetchall()}


@pytest.mark.asyncio
async def test_guideline_tool_is_opt_in_and_returns_citable_excerpts(records, monkeypatch):
    monkeypatch.setenv("CLINICALQUERY_GUIDELINES", "1")
    async with Client(create_server(records)) as client:
        assert "search_guidelines" in {tool.name for tool in await client.list_tools()}
        article = await client.call_tool(
            "search_guidelines", {"query": "Does the diabetes screening guideline discuss A1c?"}
        )
        matches = article.structured_content["matches"]
        assert len(matches) == 1
        assert matches[0]["url"].endswith("/screening-for-prediabetes-and-type-2-diabetes")
        assert "HbA1c" in matches[0]["excerpt"]
        missing = await client.call_tool("search_guidelines", {"query": "poison ivy"})
        assert missing.structured_content == {"matches": []}


def test_action_write_is_idempotent_and_rechecks_replayed_payload(tmp_path):
    db = tmp_path / "actions.duckdb"
    first = write_followup(db, "action-id", "a", "Review synthetic record")
    replay = write_followup(db, "action-id", "a", "Review synthetic record")
    assert first["created"] is True
    assert replay == {**first, "created": False}
    with pytest.raises(ToolInputError, match="already used"):
        write_followup(db, "action-id", "b", "Different request")
    with duckdb.connect(str(db), read_only=True) as connection:
        assert connection.execute("SELECT action_id, patient_id FROM actions").fetchall() == [
            ("action-id", "a")
        ]
