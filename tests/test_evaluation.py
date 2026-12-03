from datetime import date

from clinicalquery.evaluation import _matches_table, _score_reference


def test_an_empty_answer_still_requires_successful_sql_evidence():
    case = {"columns": ["patient_id"], "rows": []}
    result = {**case, "status": "answered", "tool_calls": []}

    assert _score_reference(case, result) == {
        "answer_match": True,
        "tool_match": False,
        "evidence_match": False,
        "failure": "missing_successful_sql_or_unexpected_action",
    }


def test_exact_matching_preserves_row_order_and_normalizes_dates_and_numbers():
    expected = {"columns": ["day", "patient_count"], "rows": [(date(2020, 1, 1), 2), (None, 1)]}
    equivalent = {"columns": expected["columns"], "rows": [["2020-01-01", "2"], [None, 1.0]]}

    assert _matches_table(expected, equivalent)
    assert not _matches_table(expected, {**equivalent, "rows": equivalent["rows"][::-1]})
    assert not _matches_table(expected, {**equivalent, "rows": [["2020-01-01", 2], [None, True]]})


def test_failure_labels_distinguish_sql_and_answer_errors():
    case = {"columns": ["patient_count"], "rows": [(57,)]}
    response = {"columns": case["columns"], "rows": [[56]], "status": "answered"}
    sql_call = {"name": "run_readonly_sql", "status": "ok", "output": response.copy()}
    response["tool_calls"] = [sql_call]

    assert _score_reference(case, response)["failure"] == "wrong_sql_result"
    sql_call["output"]["rows"] = [[57]]
    assert _score_reference(case, response)["failure"] == "answer_differed_from_correct_tool_result"
