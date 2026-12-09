"""Offline tests: scripted model replies (ReplayChatCompletionClient), real tools, real group chat.
No API key or internet needed. Run: python -m pytest -q tests"""
import asyncio
import json
import sys
from pathlib import Path

import pytest
from autogen_core import FunctionCall
from autogen_core.models import CreateResult, ModelInfo, RequestUsage
from autogen_ext.models.replay import ReplayChatCompletionClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import advisory_team as at  # noqa: E402
from airwatch_tools import AirWatchTools, fault_mask  # noqa: E402

INFO = ModelInfo(vision=False, function_calling=True, json_output=False, family="unknown", structured_output=False)
SOURCE = "Source: AirWatch NCR analysis of station data (CPCB AQI method)"


def calls(*specs):
    """A model reply that asks for tool calls: calls(("daily_aqi", {...}), ...)."""
    return CreateResult(finish_reason="function_calls", cached=False, usage=RequestUsage(prompt_tokens=0, completion_tokens=0),
                        content=[FunctionCall(id=f"c{i}", name=n, arguments=json.dumps(a)) for i, (n, a) in enumerate(specs)])


def client(*replies):
    return ReplayChatCompletionClient(list(replies), model_info=INFO)


def run(c, task="Advisory for schools near ITO for 5 November 2026", **kw):
    return asyncio.run(at.run_task(c, "test", task, show=False, **kw))


ANALYST_TURN = [calls(("daily_aqi", {"station_id": "ITO", "start_date": "2026-11-05", "end_date": "2026-11-05"}),
                      ("sensor_faults", {"station_id": "ITO"})),
                "DATA READY\nITO on 5 November: AQI 360, Very Poor. No faulty readings."]
ADVISOR_TURN = [calls(("activity_advice", {"aqi": 360, "activity": "school assembly", "sensitive": True})),
                "- Hold the assembly indoors (decision: avoid)."]
GOOD_DRAFT = f"# ITO: Very Poor air\n| Station | AQI | Category |\n|---|---|---|\n| ITO | 360 | Very Poor |\n- Assembly indoors.\n{SOURCE}"
REVIEW_OK = [calls(("check_draft", {"max_words": 200})), "APPROVE\nAll checks passed."]


# ---------------------------------------------------------------- tools
def test_daily_aqi_known_value_and_board():
    t = AirWatchTools()
    r = t.daily_aqi("ito", "2026-11-05", "2026-11-05")
    assert r["days"][0]["aqi"] == 360 and r["days"][0]["category"] == "Very Poor"
    assert 360.0 in t.board.facts


def test_gurugram_faults_and_skipped_day():
    t = AirWatchTools()
    assert t.sensor_faults("GGN")["by_reason"] == {"stuck": 10, "negative": 1, "spike": 1}
    day = t.daily_aqi("GGN", "2026-11-06", "2026-11-06")["days"][0]
    assert day["aqi"] is None and day["valid_hours"] == 14


def test_trends():
    t = AirWatchTools()
    assert t.trend_summary("NOI")["trend"].startswith("increasing")
    assert t.trend_summary("DW")["trend"].startswith("decreasing")
    assert t.trend_summary("ITO")["trend"] == "no significant trend"


@pytest.mark.parametrize("call,message", [
    (lambda t: t.daily_aqi("FBD", "2026-11-01", "2026-11-02"), "Unknown station"),
    (lambda t: t.daily_aqi("AV", "2026-12-01", "2026-12-02"), "Data covers 2026-11-01 to 2026-11-14"),
    (lambda t: t.daily_aqi("AV", "05-11-2026", "2026-11-06"), "YYYY-MM-DD"),
    (lambda t: t.activity_advice(900, "walk"), "between 0 and 500"),
    (lambda t: t.activity_advice(200, "swimming"), "activity must be one of"),
])
def test_tools_return_errors_instead_of_raising(call, message):
    assert message in call(AirWatchTools())["error"]


def test_check_draft_finds_problems():
    t = AirWatchTools()
    t.daily_aqi("GGN", "2026-11-05", "2026-11-05"); t.sensor_faults("GGN")
    t.board.drafts.append("Gurugram AQI was 226 yesterday and 333 last week. " + "word " * 80)
    r = t.check_draft(60)
    assert not r["within_word_limit"] and not r["has_source_line"]
    assert r["unverified_numbers"] == [333.0] and "sensor faults were found" in r["problems"][-1]


def test_fault_mask_ignores_normal_variation():
    normal = [150, 160, 172, 180, 170, 150, 128, 110, 96, 88, 85, 90, 105, 125, 140, 152]
    assert all(r is None for r in fault_mask(normal))
    assert fault_mask([100, 104, 98, 640, 101, 99, 103, 97])[3] == "spike"


def test_first_line_ignores_markdown():
    assert at.first_line("\n**APPROVE**\nfine") == "APPROVE"


# ---------------------------------------------------------------- team runs
def test_approved_in_one_round():
    rec = run(client(*ANALYST_TURN, *ADVISOR_TURN, GOOD_DRAFT, *REVIEW_OK))
    assert rec.status == "approved" and rec.revisions == 0
    assert [t for _, t, _ in rec.tool_calls] == ["daily_aqi", "sensor_faults", "activity_advice", "check_draft"]
    assert rec.final_response.startswith("# ITO") and SOURCE in rec.final_response


def test_feedback_round_then_approval():
    bad_draft = "ITO AQI was 365, Very Poor. Assembly indoors."     # wrong number, no source line
    rec = run(client(*ANALYST_TURN, *ADVISOR_TURN, bad_draft,
                     calls(("check_draft", {"max_words": 200})), "REVISE\n- 365 is not in the data\n- add the Source line",
                     "DATA READY - no new data needed.", "No change to advice.", GOOD_DRAFT, *REVIEW_OK))
    assert rec.status == "approved" and rec.revisions == 1
    checks = [r for s, k, r in rec.messages if s == "Reviewer" and k == "ToolCallExecutionEvent"]
    assert "365" in checks[0] and "all_checks_passed\": true" in checks[1].replace("'", '"').replace("True", "true")


def test_insufficient_input_stops_immediately():
    rec = run(client(calls(("daily_aqi", {"station_id": "FBD", "start_date": "2026-11-01", "end_date": "2026-11-07"})),
                     "INSUFFICIENT INPUT\nFaridabad is not one of the five stations."),
              task="AQI in Faridabad last week?")
    assert rec.status == "insufficient_input"
    assert rec.final_response.startswith("More information is needed. Faridabad")


def test_message_limit_gives_unchecked_draft():
    rec = run(client(*ANALYST_TURN, *ADVISOR_TURN, GOOD_DRAFT), max_messages=4)
    assert rec.status == "stopped_at_limit"
    assert "before the Reviewer approved" in rec.final_response and "Latest draft" in rec.final_response


def test_model_failure_is_reported_not_raised():
    rec = run(client("DATA READY\nonly one reply"))          # the scripted replies run out
    assert rec.status == "error" and "could not finish" in rec.final_response


def test_empty_task():
    assert run(client(), task="  ").status == "error"


def test_log_is_saved(tmp_path):
    rec = run(client(*ANALYST_TURN, *ADVISOR_TURN, GOOD_DRAFT, *REVIEW_OK))
    text = at.save_log(rec, tmp_path).read_text()
    assert "## Tool calls" in text and "## Final response" in text and "check_draft" in text
