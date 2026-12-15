"""The report never implies that imported geometry is parametric (F22)."""

from agent_core.execution.report import build_report
from engineering.conversion import HISTORY_FREE_LIMITATION


def state(provenance):
    return {
        "status": "completed",
        "inspection": {
            "body": {"id": "ImportedShape"},
            "features": [],
            "provenance": provenance,
            "recognized": {"features": []},
        },
    }


def test_history_free_inspection_adds_the_limitation_once_and_is_kept_in_the_summary():
    report = build_report(state({"feature_history": "none"}))
    assert report["limitations"].count(HISTORY_FREE_LIMITATION) == 1
    assert (
        report["inspection"]["provenance"]["feature_history"] == "none"
        and "recognized" in report["inspection"]
    )


def test_native_and_unknown_documents_get_no_such_line():
    assert (
        HISTORY_FREE_LIMITATION
        not in build_report(state({"feature_history": "full"}))["limitations"]
    )
    assert HISTORY_FREE_LIMITATION not in build_report(state({}))["limitations"]
