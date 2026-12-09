"""
AirWatch NCR advisory team: four AutoGen agents in a round-robin group chat.

    Analyst ──> HealthAdvisor ──> Writer ──> Reviewer ──┐
       ^                                                │ REVISE
       └────────────────────────────────────────────────┘

Tools: the Analyst reads the data, the HealthAdvisor applies the activity rules, the
Reviewer checks the Writer's draft. Every number a data tool returns is written to a
shared Board, so check_draft can spot numbers in the draft that came from nowhere.

The chat ends when the first of these happens:
  1. the Reviewer's message starts with APPROVE
  2. the Analyst's message starts with INSUFFICIENT INPUT
  3. the message limit is reached (MaxMessageTermination)
  4. the time limit is reached (TimeoutTermination)
"""
from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from autogen_agentchat.agents import AssistantAgent
from autogen_agentchat.base import Response
from autogen_agentchat.conditions import FunctionalTermination, MaxMessageTermination, TimeoutTermination
from autogen_agentchat.messages import BaseChatMessage
from autogen_agentchat.teams import RoundRobinGroupChat

from agents import personas
from airwatch_tools import AirWatchTools, Board

HERE = Path(__file__).resolve().parent
GROQ_BASE_URL = "https://api.groq.com/openai/v1"
MODELS = ["llama-3.3-70b-versatile", "openai/gpt-oss-120b", "qwen/qwen3-32b"]
MAX_MESSAGES = 16
TIMEOUT_SECONDS = 600         # generous: free-tier rate limits add waiting time


# ---------------------------------------------------------------- model
def load_key(name="GROQ_API_KEY"):
    key = None
    try:
        from google.colab import userdata
        key = userdata.get(name)
    except Exception:
        pass
    key = key or os.getenv(name)
    if not key:
        raise RuntimeError(f"Add a Colab secret named {name} (notebook access on) or set the environment variable.")
    return key.strip()


def pick_model(api_key):
    from openai import OpenAI
    available = {m.id for m in OpenAI(api_key=api_key, base_url=GROQ_BASE_URL).models.list().data}
    return next(m for m in MODELS if m in available)


def make_model_client(api_key, model):
    from autogen_core.models import ModelInfo
    from autogen_ext.models.openai import OpenAIChatCompletionClient
    return OpenAIChatCompletionClient(
        model=model, api_key=api_key, base_url=GROQ_BASE_URL,
        model_info=ModelInfo(vision=False, function_calling=True, json_output=False,
                             family="unknown", structured_output=False),
        temperature=0.2, max_tokens=1500,
        max_retries=6,          # the SDK waits and retries on rate limits (HTTP 429)
        timeout=90)


# ---------------------------------------------------------------- agents
class DraftRecordingAgent(AssistantAgent):
    """An AssistantAgent that also writes each finished reply to the shared Board,
    so the Reviewer's check_draft tool can read the latest draft."""

    def __init__(self, *args, board: Board, **kwargs):
        super().__init__(*args, **kwargs)
        self._board = board

    async def on_messages_stream(self, messages, cancellation_token):
        async for item in super().on_messages_stream(messages, cancellation_token):
            if isinstance(item, Response):
                self._board.drafts.append(item.chat_message.to_text())
            yield item


def first_line(text):
    for line in str(text).strip().splitlines():
        line = line.strip().strip("*#_ ").strip()
        if line:
            return line.upper()
    return ""


def _said(messages, source, starts):
    return any(isinstance(m, BaseChatMessage) and m.source == source and first_line(m.to_text()).startswith(starts)
               for m in messages)


def approved(messages):
    return _said(messages, personas.REVIEWER["name"], "APPROVE")


def insufficient(messages):
    return _said(messages, personas.ANALYST["name"], "INSUFFICIENT INPUT")


def build_team(model_client, tools: AirWatchTools, max_messages=MAX_MESSAGES, timeout=TIMEOUT_SECONDS):
    a, h, w, r = personas.ANALYST, personas.HEALTH_ADVISOR, personas.WRITER, personas.REVIEWER
    analyst = AssistantAgent(a["name"], model_client, tools=tools.for_agent("Analyst"),
                             description=a["description"], system_message=a["system_message"],
                             reflect_on_tool_use=True, max_tool_iterations=6)
    advisor = AssistantAgent(h["name"], model_client, tools=tools.for_agent("HealthAdvisor"),
                             description=h["description"], system_message=h["system_message"],
                             reflect_on_tool_use=True, max_tool_iterations=3)
    writer = DraftRecordingAgent(w["name"], model_client, board=tools.board,
                                 description=w["description"], system_message=w["system_message"])
    reviewer = AssistantAgent(r["name"], model_client, tools=tools.for_agent("Reviewer"),
                              description=r["description"], system_message=r["system_message"],
                              reflect_on_tool_use=True, max_tool_iterations=2)
    termination = (FunctionalTermination(approved) | FunctionalTermination(insufficient)
                   | MaxMessageTermination(max_messages) | TimeoutTermination(timeout))
    return RoundRobinGroupChat([analyst, advisor, writer, reviewer], termination_condition=termination)


# ---------------------------------------------------------------- running a task
@dataclass
class RunRecord:
    title: str
    task: str
    status: str = "not run"     # approved / insufficient_input / stopped_at_limit / timed_out / error
    stop_reason: str = ""
    messages: list = field(default_factory=list)     # (source, type, text)
    tool_calls: list = field(default_factory=list)   # (agent, tool, arguments)
    revisions: int = 0
    seconds: float = 0.0
    final_response: str = ""
    error: str = ""


def _status(chat, stop_reason):
    if approved(chat):
        return "approved"
    if insufficient(chat):
        return "insufficient_input"
    if "Timeout" in stop_reason or "timeout" in stop_reason:
        return "timed_out"
    if "Maximum number of messages" in stop_reason:
        return "stopped_at_limit"
    return "stopped"


def consolidate(record: RunRecord) -> str:
    """One answer for the user, whatever way the chat ended."""
    by = lambda name: [t for s, k, t in record.messages if s == name and k != "event"]
    if record.status == "approved":
        return by("Writer")[-1].strip()
    if record.status == "insufficient_input":
        text = by("Analyst")[-1].strip()
        return "More information is needed. " + text.split("\n", 1)[-1].strip()
    if record.status == "error":
        return f"The team could not finish because of an error: {record.error}"
    parts = ["The team stopped before the Reviewer approved an advisory "
             f"({record.stop_reason or record.status}). Treat the draft below as unchecked."]
    if by("Writer"):
        parts.append("Latest draft:\n" + by("Writer")[-1].strip())
    elif by("Analyst"):
        parts.append("Analyst's findings so far:\n" + by("Analyst")[-1].strip())
    if by("Reviewer"):
        parts.append("Last review:\n" + by("Reviewer")[-1].strip())
    return "\n\n".join(parts)


async def run_task(model_client, title, task, max_messages=MAX_MESSAGES, timeout=TIMEOUT_SECONDS,
                   data_file=None, show=True):
    record = RunRecord(title, task)
    if not isinstance(task, str) or not task.strip():
        record.status, record.error = "error", "The task is empty."
        record.final_response = consolidate(record)
        return record
    tools = AirWatchTools(**({"data_file": data_file} if data_file else {}))
    team = build_team(model_client, tools, max_messages, timeout)
    start = time.perf_counter()
    try:
        result = await team.run(task=task.strip())
        for m in result.messages:
            kind = "chat" if isinstance(m, BaseChatMessage) else "event"
            if type(m).__name__ == "ToolCallRequestEvent":
                for call in m.content:
                    record.tool_calls.append((m.source, call.name, call.arguments))
            record.messages.append((m.source, kind if kind == "chat" else type(m).__name__, m.to_text()))
        chat = [m for m in result.messages if isinstance(m, BaseChatMessage)]
        record.stop_reason = result.stop_reason or ""
        record.status = _status(chat, record.stop_reason)
        record.revisions = sum(1 for m in chat if m.source == "Reviewer" and first_line(m.to_text()).startswith("REVISE"))
    except Exception as err:                       # network, rate limit after retries, bad tool call ...
        record.status, record.error = "error", f"{type(err).__name__}: {err}"
    record.seconds = round(time.perf_counter() - start, 1)
    record.final_response = consolidate(record)
    if show:
        print_record(record)
    return record


# ---------------------------------------------------------------- output
def print_record(record: RunRecord, width=100):
    print("=" * width + f"\n{record.title}\n" + "=" * width)
    for i, (source, kind, text) in enumerate(record.messages, 1):
        if kind == "ToolCallRequestEvent":
            continue                                # shown with the execution below
        label = "tool calls and results" if kind == "ToolCallExecutionEvent" else kind
        if kind not in ("chat", "ToolCallExecutionEvent"):
            continue
        shown = text if len(text) < 1500 else text[:1500] + f" ... [{len(text) - 1500} more characters in log]"
        print(f"\n--- [{i}] {source}{'' if label == 'chat' else ' (' + label + ')'} ---\n{shown}")
    print(f"\nSTATUS: {record.status} | chat messages: {sum(k == 'chat' for _, k, _ in record.messages)} | "
          f"tool calls: {len(record.tool_calls)} | revisions: {record.revisions} | {record.seconds} s")
    print(f"STOP REASON: {record.stop_reason or record.error}")
    print(f"\nFINAL RESPONSE:\n{record.final_response}\n")


def save_log(record: RunRecord, folder=HERE / "logs") -> Path:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "_", record.title.lower()).strip("_")
    lines = [f"# {record.title}", "", f"**Task:** {record.task}", "",
             f"**Status:** {record.status} · **Stop reason:** {record.stop_reason or record.error} · "
             f"**Revisions:** {record.revisions} · **Time:** {record.seconds} s", "",
             "## Tool calls", ""]
    lines += [f"- {agent}: `{tool}({args})`" for agent, tool, args in record.tool_calls] or ["- none"]
    lines += ["", "## Conversation", ""]
    for i, (source, kind, text) in enumerate(record.messages, 1):
        if kind == "ToolCallRequestEvent":
            continue
        tag = "" if kind == "chat" else " (tool results)" if kind == "ToolCallExecutionEvent" else f" ({kind})"
        lines += [f"### [{i}] {source}{tag}", "", text.strip(), ""]
    lines += ["## Final response", "", record.final_response, ""]
    path = folder / f"{slug}.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path
