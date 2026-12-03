import os
from pathlib import Path
from uuid import uuid4

import duckdb

# Keep code strings and mixed observation values verbatim. Parse only the dates
# and times used for filtering and ordering.
TABLE_COLUMNS = {
    "patients": {
        "id": "VARCHAR",
        "birthdate": "DATE",
        "deathdate": "DATE",
        "first": "VARCHAR",
        "last": "VARCHAR",
        "gender": "VARCHAR",
    },
    "encounters": {
        "id": "VARCHAR",
        "start": "TIMESTAMPTZ",
        "stop": "TIMESTAMPTZ",
        "patient": "VARCHAR",
        "encounterclass": "VARCHAR",
        "code": "VARCHAR",
        "description": "VARCHAR",
        "reasoncode": "VARCHAR",
        "reasondescription": "VARCHAR",
    },
    "conditions": {
        "start": "TIMESTAMPTZ",
        "stop": "TIMESTAMPTZ",
        "patient": "VARCHAR",
        "encounter": "VARCHAR",
        "code": "VARCHAR",
        "description": "VARCHAR",
    },
    "observations": {
        "date": "TIMESTAMPTZ",
        "patient": "VARCHAR",
        "encounter": "VARCHAR",
        "code": "VARCHAR",
        "description": "VARCHAR",
        "value": "VARCHAR",
        "units": "VARCHAR",
        "type": "VARCHAR",
    },
    "medications": {
        "start": "TIMESTAMPTZ",
        "stop": "TIMESTAMPTZ",
        "patient": "VARCHAR",
        "encounter": "VARCHAR",
        "code": "VARCHAR",
        "description": "VARCHAR",
        "reasoncode": "VARCHAR",
        "reasondescription": "VARCHAR",
    },
}


def validate_relationships(connection: duckdb.DuckDBPyConnection, counts: dict[str, int]) -> None:
    for table in ("patients", "encounters"):
        (unique_ids,) = connection.execute(f"SELECT COUNT(DISTINCT id) FROM {table}").fetchone()
        if not counts[table] or unique_ids != counts[table]:
            raise ValueError(f"{table}.id must be populated and unique in a non-empty table")

    for table in ("encounters", "conditions", "observations", "medications"):
        (unmatched,) = connection.execute(
            f"""
            SELECT COUNT(*)
            FROM {table} AS event
            LEFT JOIN patients ON event.patient = patients.id
            WHERE patients.id IS NULL
            """
        ).fetchone()
        if unmatched:
            raise ValueError(f"{table} has {unmatched} rows without a matching patient")

    for table in ("conditions", "observations", "medications"):
        (unmatched,) = connection.execute(
            f"""
            SELECT COUNT(*)
            FROM {table} AS event
            LEFT JOIN encounters
                ON event.encounter = encounters.id AND event.patient = encounters.patient
            WHERE event.encounter IS NOT NULL AND encounters.id IS NULL
            """
        ).fetchone()
        if unmatched:
            raise ValueError(f"{table} has {unmatched} rows without a matching patient encounter")


def load_synthea(csv_dir: Path, database: Path) -> dict[str, int]:
    """Import the five supported CSVs and publish the validated database once."""
    if database.exists():
        raise FileExistsError(f"database already exists at {database}; choose another --db path")

    missing = [
        f"{table}.csv" for table in TABLE_COLUMNS if not (csv_dir / f"{table}.csv").is_file()
    ]
    if missing:
        raise FileNotFoundError(f"missing CSV files in {csv_dir}: {', '.join(missing)}")

    database.parent.mkdir(parents=True, exist_ok=True)
    counts = {}
    staging_db = database.with_name(f".{database.name}-{uuid4().hex}.tmp")
    try:
        with duckdb.connect(str(staging_db)) as connection:
            connection.execute("SET TimeZone = 'UTC'")
            for table, columns in TABLE_COLUMNS.items():
                source = csv_dir / f"{table}.csv"
                projection = ", ".join(
                    f'CAST("{column}" AS {kind}) AS "{column}"' for column, kind in columns.items()
                )
                try:
                    connection.execute(
                        f"""
                        CREATE TABLE {table} AS
                        SELECT {projection}
                        FROM read_csv(?, header = true, all_varchar = true)
                        """,
                        [str(source.resolve())],
                    )
                except duckdb.Error as error:
                    raise ValueError(f"could not load {source}: {error}") from error
                (counts[table],) = connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
            validate_relationships(connection, counts)

        # Same filesystem, atomic, and fails if another loader published first.
        os.link(staging_db, database)
    finally:
        staging_db.unlink(missing_ok=True)
        staging_db.with_name(f"{staging_db.name}.wal").unlink(missing_ok=True)
    return counts
