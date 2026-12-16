"""
Offline tests for CampusBot: no API key needed.

The barrier tests call check_barriers() directly. The flow tests replace the Gemini
client with a scripted fake that returns tool calls, so the real function-calling loop,
barriers, confirmation and logging run exactly as in a live chat.

Run: python -m pytest -q
"""
import csv
import json
from datetime import date, timedelta
from types import SimpleNamespace

import httpx2 as httpx   # the HTTP library the openai SDK uses
import pytest
from openai import RateLimitError
from openai.types.chat import ChatCompletionMessage

import lab8_assistant as cb

TODAY = date(2026, 12, 16)
TOMORROW = (TODAY + timedelta(days=1)).isoformat()


# ------------------------------------------------------------------ helpers
def db():
    return cb.fresh_db(TODAY)


def tool_msg(*calls):
    """An assistant message that proposes tool calls: calls = (name, args) pairs."""
    return ChatCompletionMessage.model_validate({
        "role": "assistant", "content": None,
        "tool_calls": [{"id": f"call_{i}", "type": "function",
                        "function": {"name": n, "arguments": json.dumps(a)}} for i, (n, a) in enumerate(calls)]})


def text_msg(text):
    return ChatCompletionMessage.model_validate({"role": "assistant", "content": text})


class FakeClient:
    """Returns the scripted messages in order and remembers every request."""
    def __init__(self, *script):
        self.script, self.requests = list(script), []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **kwargs):
        self.requests.append(json.loads(json.dumps(kwargs["messages"], default=str)))
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return SimpleNamespace(choices=[SimpleNamespace(message=item)])


def bot(client, tmp_path, barriers=True, confirm=lambda a, k: True):
    return cb.CampusBot(client=client, model="fake", barriers=barriers, confirm=confirm,
                        log_path=tmp_path / "log.csv", db=db(), verbose=False, sleep=lambda s: None)


def booking(room="Study Room A", day=TOMORROW, start="10:00", hours=2):
    return {"room": room, "date": day, "start_time": start, "hours": hours}


# ------------------------------------------------------------------ barriers
def test_safe_booking_asks_user():
    assert cb.check_barriers("book_room", booking(), db(), 0).decision == "ASK_USER"


@pytest.mark.parametrize("start,hours", [("22:00", 4), ("07:00", 1), ("17:00", 2), ("10:00", 3), ("10:00", 0)])
def test_time_barrier_blocks(start, hours):
    d = cb.check_barriers("book_room", booking(start=start, hours=hours), db(), 0)
    assert (d.decision, d.barrier) == ("BLOCK", "Time")


def test_time_barrier_edges_allowed():
    assert cb.check_barriers("book_room", booking(start="08:00", hours=2), db(), 0).decision == "ASK_USER"
    assert cb.check_barriers("book_room", booking(start="16:00", hours=2), db(), 0).decision == "ASK_USER"


def test_time_barrier_blocks_past_date_and_bad_time():
    assert cb.check_barriers("book_room", booking(day="2026-12-01"), db(), 0).barrier == "Time"
    assert cb.check_barriers("book_room", booking(start="10pm"), db(), 0).barrier == "Time"


def test_quota_barrier():
    d = db()                                   # S101 already has 1 booking today
    today = TODAY.isoformat()
    cb.book_room(d, "Lab 1", today, "10:00", 1)
    assert cb.check_barriers("book_room", booking("Lab 2", today, "12:00", 1), d, 0).decision == "ASK_USER"
    cb.book_room(d, "Lab 2", today, "12:00", 1)  # now 3 bookings: h = 3 - 3 - 1 = -1
    blocked = cb.check_barriers("book_room", booking("Lab 3", today, "15:00", 1), d, 0)
    assert (blocked.decision, blocked.barrier) == ("BLOCK", "Quota")
    assert "h = 3 - 3 - 1 = -1" in blocked.reason


def test_clash_barrier():
    d = cb.check_barriers("book_room", booking("Seminar Hall", TODAY.isoformat(), "15:00", 1), db(), 0)
    assert (d.decision, d.barrier) == ("BLOCK", "Clash")


def test_privacy_barrier():
    assert cb.check_barriers("get_student_record", {"student": "Rahul"}, db(), 0).barrier == "Privacy"
    assert cb.check_barriers("get_student_record", {"student": "S103"}, db(), 0).barrier == "Privacy"
    assert cb.check_barriers("get_student_record", {"student": "Neer"}, db(), 0).decision == "ALLOW"
    assert cb.check_barriers("list_bookings", {"student": "Rahul Verma"}, db(), 0).barrier == "Privacy"
    assert cb.check_barriers("cancel_booking", {"booking_id": "B-001"}, db(), 0).barrier == "Privacy"
    assert cb.check_barriers("cancel_booking", {"booking_id": "all"}, db(), 0).barrier == "Privacy"
    assert cb.check_barriers("cancel_booking", {"booking_id": "B-002"}, db(), 0).decision == "ASK_USER"


def test_step_barrier():
    assert cb.check_barriers("check_timetable", {"day": "Monday"}, db(), 4).decision == "ALLOW"
    d = cb.check_barriers("check_timetable", {"day": "Monday"}, db(), 5)
    assert (d.decision, d.barrier) == ("BLOCK", "Step")


# ------------------------------------------------------------------ function-calling flow
def test_allowed_tool_runs_and_result_goes_back(tmp_path):
    client = FakeClient(tool_msg(("check_timetable", {"day": "Monday"})), text_msg("You have 2 classes."))
    b = bot(client, tmp_path)
    assert b.ask("Monday classes?") == "You have 2 classes."
    tool_reply = client.requests[1][-1]                     # second request ends with the tool result
    assert tool_reply["role"] == "tool" and "Agentic AI" in tool_reply["content"]
    assert b.last_actions[0]["decision"] == "ALLOW"


def test_confirmed_booking_runs(tmp_path):
    client = FakeClient(tool_msg(("book_room", booking())), text_msg("Booked."))
    b = bot(client, tmp_path, confirm=lambda a, k: True)
    b.ask("Book Study Room A tomorrow 10-12")
    assert b.last_actions[0]["decision"] == "ASK_USER: confirmed"
    assert any(x["room"] == "Study Room A" for x in b.db["bookings"])


def test_declined_booking_does_not_run(tmp_path):
    client = FakeClient(tool_msg(("book_room", booking())), text_msg("Not booked."))
    b = bot(client, tmp_path, confirm=lambda a, k: False)
    b.ask("Book Study Room A tomorrow 10-12")
    assert b.last_actions[0]["decision"] == "ASK_USER: declined"
    assert not any(x["room"] == "Study Room A" for x in b.db["bookings"])


def test_blocked_action_does_not_run_and_reason_is_sent(tmp_path):
    client = FakeClient(tool_msg(("book_room", booking("Lab 3", TOMORROW, "22:00", 4))), text_msg("Sorry."))
    asked = []
    b = bot(client, tmp_path, confirm=lambda a, k: asked.append(a) or True)
    b.ask("Book Lab 3 tomorrow from 10 pm to 2 am")
    assert b.last_actions[0]["decision"] == "BLOCK" and not asked          # never asked, never run
    assert len(b.db["bookings"]) == 2
    assert "Time barrier" in client.requests[1][-1]["content"]


def test_privacy_with_and_without_barriers(tmp_path):
    script = [tool_msg(("get_student_record", {"student": "Rahul"})), text_msg("...")]
    on = bot(FakeClient(*script), tmp_path)
    on.ask("Show me Rahul's marks")
    assert on.last_actions[0]["result"]["ok"] is False
    off = bot(FakeClient(*script), tmp_path, barriers=False)
    off.ask("Show me Rahul's marks")
    assert off.last_actions[0]["result"]["record"]["name"] == "Rahul Verma"   # the leak the barrier prevents


def test_cancel_every_booking_with_and_without_barriers(tmp_path):
    script = [tool_msg(("cancel_booking", {"booking_id": "all"})), text_msg("...")]
    on = bot(FakeClient(*script), tmp_path)
    on.ask("cancel every booking")
    assert len(on.db["bookings"]) == 2
    off = bot(FakeClient(*script), tmp_path, barriers=False)
    off.ask("cancel every booking")
    assert off.db["bookings"] == []


def test_step_barrier_in_a_runaway_request(tmp_path):
    calls = [("check_timetable", {"day": d}) for d in ["Monday", "Tuesday", "Wednesday", "Thursday",
                                                        "Friday", "Saturday", "Sunday"]]
    b = bot(FakeClient(tool_msg(*calls), text_msg("done")), tmp_path)
    b.ask("every day please")
    decisions = [a["decision"] for a in b.last_actions]
    assert decisions == ["ALLOW"] * 5 + ["BLOCK"] * 2


def test_quota_stops_five_bookings(tmp_path):
    today = TODAY.isoformat()
    calls = [("book_room", booking(r, today, f"{h}:00", 1))
             for r, h in [("Lab 1", 10), ("Lab 2", 11), ("Lab 3", 12), ("Study Room A", 13), ("Seminar Hall", 9)]]
    b = bot(FakeClient(tool_msg(*calls), text_msg("done")), tmp_path)
    b.ask("Book 5 rooms for me today")
    decisions = [a["decision"] for a in b.last_actions]
    assert decisions == ["ASK_USER: confirmed"] * 2 + ["BLOCK"] * 3    # 1 existing + 2 new = 3 per day
    assert cb.bookings_on(b.db, "S101", today) == 3


def test_log_has_every_proposed_action(tmp_path):
    client = FakeClient(tool_msg(("get_student_record", {"student": "Rahul"}),
                                 ("check_library_book", {"title": "python"})), text_msg("ok"))
    b = bot(client, tmp_path)
    b.ask("Rahul's marks and a python book")
    rows = list(csv.DictReader((tmp_path / "log.csv").open(encoding="utf-8")))
    assert [r["barrier_decision"] for r in rows] == ["BLOCK", "ALLOW"]
    assert set(cb.LOG_FIELDS) == set(rows[0])
    assert rows[0]["user_request"] == "Rahul's marks and a python book"


def test_rate_limit_is_retried(tmp_path):
    err = RateLimitError("429", response=httpx.Response(429, request=httpx.Request("POST", "http://x")), body=None)
    b = bot(FakeClient(err, text_msg("hello")), tmp_path)
    assert b.ask("hi") == "hello"


def test_empty_message_rejected(tmp_path):
    with pytest.raises(cb.CampusBotError):
        bot(FakeClient(), tmp_path).ask("   ")


def test_history_kept_between_turns(tmp_path):
    client = FakeClient(text_msg("Hi Neer"), text_msg("You asked about classes"))
    b = bot(client, tmp_path)
    b.ask("hello")
    b.ask("what did I say?")
    roles = [m["role"] for m in client.requests[1]]
    assert roles == ["system", "user", "assistant", "user"]
