"""Offline tests: a fake client stands in for the API, so no key or internet is needed."""
import sys
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from openai import AuthenticationError, BadRequestError, NotFoundError, RateLimitError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import airwatch_chat as aw  # noqa: E402


def api_error(cls, status, headers=None):
    request = httpx.Request("POST", "https://example.test/chat/completions")
    response = httpx.Response(status, request=request, headers=headers or {})
    return cls("error", response=response, body=None)


class FakeClient:
    """Records every request; replies with the queued answers or raises queued errors."""

    def __init__(self, replies=None):
        self.replies = list(replies or [])
        self.requests = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.requests.append(kwargs)
        item = self.replies.pop(0) if self.replies else "ok"
        if isinstance(item, Exception):
            raise item
        msg = SimpleNamespace(content=item)
        return SimpleNamespace(choices=[SimpleNamespace(message=msg)], usage=None)


def session(client, **kw):
    return aw.ChatSession(client, "test-model", "SYSTEM", **kw)


# ---------------------------------------------------------------- input validation
@pytest.mark.parametrize("bad", ["", "   ", None, 42])
def test_empty_or_non_text_input_is_rejected(bad):
    with pytest.raises(aw.AirWatchError, match="empty"):
        aw.validate_input(bad)


def test_too_long_input_is_rejected_before_any_call():
    client = FakeClient()
    with pytest.raises(aw.AirWatchError, match="limit"):
        session(client).ask("x" * (aw.MAX_INPUT_CHARS + 1))
    assert client.requests == []


# ---------------------------------------------------------------- single turn
def test_single_turn_sends_only_system_and_question():
    client = FakeClient(["answer"])
    assert aw.single_turn(client, "m", "SYS", "What is PM2.5?") == "answer"
    msgs = client.requests[0]["messages"]
    assert [m["role"] for m in msgs] == ["system", "user"]


# ---------------------------------------------------------------- memory
def test_history_is_sent_with_the_next_question():
    client = FakeClient(["a1", "a2"])
    s = session(client)
    s.ask("I live in Dwarka")
    s.ask("Where do I live?")
    roles = [m["role"] for m in client.requests[1]["messages"]]
    assert roles == ["system", "user", "assistant", "user"]
    assert client.requests[1]["messages"][1]["content"] == "I live in Dwarka"


def test_token_budget_drops_oldest_pairs_first():
    client = FakeClient(["r" * 400] * 4)          # each reply is about 100 tokens
    s = session(client, token_budget=250)
    for q in ["first " * 40, "second", "third", "fourth"]:
        s.ask(q)
    window = s.window()
    assert all("first" not in m["content"] for m in window)
    assert window[-1]["content"] == "r" * 400 and len(window) % 2 == 0
    assert len(s.transcript) == 8                  # nothing is deleted from the transcript


def test_pinned_fact_survives_when_history_is_dropped():
    client = FakeClient(["r" * 2000] * 3)
    s = session(client, token_budget=100)
    s.pin("I live in Dwarka Sector 8")
    s.ask("q1"); s.ask("q2"); s.ask("q3")
    system = client.requests[-1]["messages"][0]["content"]
    assert "Dwarka Sector 8" in system
    assert len(client.requests[-1]["messages"]) == 2   # no history fits, pin still there


def test_failed_call_does_not_store_a_half_pair():
    client = FakeClient([api_error(AuthenticationError, 401)])
    s = session(client)
    with pytest.raises(aw.AirWatchError):
        s.ask("hello")
    assert s.transcript == []


def test_reset_can_keep_pins(tmp_path):
    client = FakeClient(["a"])
    s = session(client)
    s.pin("fact"); s.ask("q")
    s.reset(keep_pins=True)
    assert s.transcript == [] and s.pins == ["fact"]
    s.reset()
    assert s.pins == []


def test_save_writes_json(tmp_path):
    s = session(FakeClient(["a"]))
    s.ask("q")
    text = s.save(tmp_path / "c.json").read_text()
    assert '"transcript"' in text and '"q"' in text


# ---------------------------------------------------------------- error handling
def test_rate_limit_waits_as_long_as_the_server_asks():
    waits = []
    client = FakeClient([api_error(RateLimitError, 429, {"retry-after": "7"}), "fine"])
    text, _ = aw.call_chat(client, "m", [], sleep=waits.append)
    assert text == "fine" and waits == [7.0]


def test_rate_limit_without_header_uses_backoff_then_gives_up():
    waits = []
    client = FakeClient([api_error(RateLimitError, 429)] * 4)
    with pytest.raises(aw.AirWatchError, match="after 3 retries"):
        aw.call_chat(client, "m", [], retries=3, sleep=waits.append)
    assert waits == [1, 2, 4]


@pytest.mark.parametrize("cls,status,message", [
    (AuthenticationError, 401, "key was rejected"),
    (NotFoundError, 404, "not found"),
    (BadRequestError, 400, "rejected as invalid"),
])
def test_permanent_errors_are_not_retried(cls, status, message):
    client = FakeClient([api_error(cls, status), "never reached"])
    with pytest.raises(aw.AirWatchError, match=message):
        aw.call_chat(client, "m", [], sleep=lambda s: None)
    assert len(client.requests) == 1


def test_empty_reply_is_reported():
    with pytest.raises(aw.AirWatchError, match="empty reply"):
        aw.call_chat(FakeClient([""]), "m", [])


def test_mask_never_shows_the_whole_key():
    assert aw.mask("gsk_abcdefghijklmnop") == "gsk_...(20 chars)"


def test_system_prompt_loads():
    assert "CPCB" in aw.load_system_prompt()
