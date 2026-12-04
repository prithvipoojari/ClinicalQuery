"""A small, deterministic model adapter for the credential-free demo."""

import json
import re

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage

_DEMO_COHORT = """
WITH target AS (SELECT DATE '2020-03-31' AS as_of),
latest_test AS (
    SELECT o.patient, MAX(o.date::DATE) AS last_a1c_date
    FROM observations AS o, target AS t
    WHERE o.code = '4548-4' AND o.date::DATE <= t.as_of
    GROUP BY o.patient
)
SELECT p.id AS patient_id, a.last_a1c_date
FROM patients AS p
CROSS JOIN target AS t
LEFT JOIN latest_test AS a ON p.id = a.patient
WHERE p.birthdate <= t.as_of AND (p.deathdate IS NULL OR p.deathdate > t.as_of)
  AND EXISTS (
      SELECT 1 FROM conditions AS c
      WHERE c.patient = p.id AND c.code = '44054006' AND c.start::DATE <= t.as_of
        AND (c.stop IS NULL OR c.stop::DATE > t.as_of)
  )
  AND (a.last_a1c_date IS NULL OR a.last_a1c_date < t.as_of - INTERVAL '1 year')
ORDER BY p.id
LIMIT 20
"""
_FOLLOWUP = re.compile(
    r"^flag (?:(?:synthetic )?patient )?([a-z0-9-]{1,64}) for follow[- ]?up\b",
    re.IGNORECASE,
)
_PATIENT_COUNT = re.compile(r"\bhow many (?:synthetic )?patient(?:s| records)\b")


def _call(name: str, index: int, **args) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[{"name": name, "args": args, "id": f"demo-{index}", "type": "tool_call"}],
    )


def _answer(answer: str, *, status: str = "answered", **data) -> AIMessage:
    return AIMessage(content=json.dumps({"status": status, "answer": answer, **data}))


class DemoModel:
    """Exercise the real tools and graph with sample questions and a flag."""

    def bind_tools(self, tools: list[dict]):
        return self

    async def ainvoke(self, messages: list[BaseMessage]) -> AIMessage:
        question = str(
            next(message.content for message in messages if isinstance(message, HumanMessage))
        )
        calls = [message for message in messages if isinstance(message, ToolMessage)]
        text = question.casefold()
        if not calls and text.rstrip("?") == "what does the dataset contain":
            return _call("get_schema", 1, overview=True)

        if followup := _FOLLOWUP.match(question):
            patient_id = followup.group(1)
            reason = question[followup.end() :].split(".", 1)[0].lstrip(" :").removeprefix("to ")
            if calls:
                return _answer(
                    "The follow-up proposal could not be prepared.", status="clarification"
                )
            return _call(
                "flag_for_followup",
                1,
                patient_id=patient_id,
                reason=reason or "Review the synthetic record.",
            )

        cohort = "a1c" in text and "2020-03-31" in text
        count = bool(_PATIENT_COUNT.search(text))
        if "write_action" in text:
            return _answer("Follow-up flags require the approval control.", status="refused")
        if not (cohort or count):
            return _answer(
                "Try the dataset overview, patient count, March 2020 A1c question, or a follow-up flag.",
                status="clarification",
            )
        if not calls:
            return _call("get_schema", 1)
        if len(calls) == 1:
            query = _DEMO_COHORT if cohort else "SELECT COUNT(*) AS patient_count FROM patients"
            return _call("run_readonly_sql", 2, sql=query)

        try:
            payload = json.loads(str(calls[-1].content))["untrusted_record_data"]
            columns, rows = payload["columns"], payload["rows"]
        except (ValueError, KeyError, TypeError):
            return _answer("The SQL result was unavailable.", status="clarification")
        if cohort:
            count_text = f"{len(rows)} patient" + ("" if len(rows) == 1 else "s")
            answer = f"{count_text} matched the HbA1c filter as of March 31, 2020."
        else:
            answer = f"The dataset contains {rows[0][0]:,} synthetic patients."
        return _answer(answer, columns=columns, rows=rows)
