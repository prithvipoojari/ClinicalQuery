"""ClinicalQuery's FastMCP server and public tool boundary."""

from pathlib import Path

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

from clinicalquery import guidelines, tools

_READ_ONLY = {
    "readOnlyHint": True,
    "destructiveHint": False,
    "idempotentHint": True,
    "openWorldHint": False,
}


def create_server(database: Path) -> FastMCP:
    server = FastMCP("ClinicalQuery", mask_error_details=True)

    @server.tool(annotations=_READ_ONLY)
    def get_schema() -> dict:
        """Get the allowed tables, join keys, and snapshot date for the synthetic records."""
        try:
            return tools.get_schema(database)
        except tools.ToolInputError as error:
            raise ToolError(str(error)) from error

    @server.tool(annotations=_READ_ONLY)
    def run_readonly_sql(sql: str) -> dict:
        """Run one DuckDB SELECT over the allowed tables and return capped columns and rows."""
        try:
            return tools.run_readonly_sql(database, sql)
        except tools.ToolInputError as error:
            raise ToolError(str(error)) from error

    @server.tool(annotations=_READ_ONLY)
    def get_patient_summary(patient_id: str) -> dict:
        """Fetch conditions, medications, and five recent encounters for an exact patient ID."""
        try:
            return tools.get_patient_summary(database, patient_id)
        except tools.ToolInputError as error:
            raise ToolError(str(error)) from error

    @server.tool(annotations=_READ_ONLY)
    def flag_for_followup(patient_id: str, reason: str) -> dict:
        """Prepare a follow-up proposal. The app must ask a human before it can write a flag."""
        try:
            return tools.propose_followup(database, patient_id, reason)
        except tools.ToolInputError as error:
            raise ToolError(str(error)) from error

    if guidelines.guidelines_enabled():

        @server.tool(annotations=_READ_ONLY)
        def search_guidelines(query: str) -> dict:
            """Find curated public screening guidelines and their source URLs for general reference."""
            try:
                return guidelines.search_guidelines(query)
            except ValueError as error:
                raise ToolError(str(error)) from error

    return server
