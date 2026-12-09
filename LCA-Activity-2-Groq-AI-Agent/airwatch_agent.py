"""
AirWatch NCR agent: function calling on Groq's free tier with the OpenAI Python SDK.

Loop:  user question -> model (with the tool schemas) -> tool calls? -> run the Python
functions -> send the results back -> ... -> final answer written from real results.
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field

from openai import (APIConnectionError, APITimeoutError, AuthenticationError, BadRequestError,
                    InternalServerError, NotFoundError, OpenAI, RateLimitError)

from airwatch_tools import TOOLS, execute_tool

GROQ_BASE_URL = "https://api.groq.com/openai/v1"
MODEL_PREFERENCE = ["llama-3.3-70b-versatile", "openai/gpt-oss-120b", "qwen/qwen3-32b", "llama-3.1-8b-instant"]

SYSTEM_PROMPT = """You are AirWatch NCR, an air quality agent for Delhi NCR.
- Use the tools for EVERY calculation: AQI, averages, comparisons and activity decisions. Never do the arithmetic yourself.
- If the user gives hourly readings, call average_readings first, then calculate_aqi with the averages.
- Use only numbers the user gave. If the readings needed for a calculation are missing, ask for them and do not call any tool.
- If a tool returns an error, explain the problem simply and say what the user should correct.
- If the request has nothing to do with air quality, say briefly that you only help with air quality questions.
- Final answer: the key numbers first (AQI, category, dominant pollutant), then one or two practical sentences. Under 120 words."""


class AgentError(Exception):
    """A problem the user should see in plain words."""


def load_key(name="GROQ_API_KEY"):
    """Colab Secrets first, then an environment variable. Never printed in full."""
    key = None
    try:
        from google.colab import userdata
        key = userdata.get(name)
    except Exception:
        pass
    key = key or os.getenv(name)
    if not key:
        raise AgentError(f"Add a Colab secret named {name} (with notebook access on), "
                         f"or set the {name} environment variable.")
    return key.strip()


def connect(api_key, base_url=GROQ_BASE_URL):
    """Client plus the first available model from the preference list."""
    client = OpenAI(api_key=api_key, base_url=base_url, timeout=60, max_retries=0)
    try:
        available = {m.id for m in client.models.list().data}
    except AuthenticationError as err:
        raise AgentError("Groq rejected the API key. Check the GROQ_API_KEY secret.") from err
    model = next((m for m in MODEL_PREFERENCE if m in available), None)
    if model is None:
        raise AgentError("None of the preferred tool-calling models is available.")
    return client, model


@dataclass
class ToolCallRecord:
    name: str
    arguments: str
    result: dict


@dataclass
class AgentResult:
    question: str
    answer: str = ""
    tool_calls: list = field(default_factory=list)
    rounds: int = 0
    error: str | None = None


class AirWatchAgent:
    def __init__(self, client, model, system_prompt=SYSTEM_PROMPT, max_rounds=5, sleep=time.sleep):
        self.client, self.model = client, model
        self.system_prompt, self.max_rounds, self.sleep = system_prompt, max_rounds, sleep

    def _complete(self, messages, use_tools, retries=3):
        kwargs = {"model": self.model, "messages": messages, "temperature": 0.0, "max_tokens": 1200}
        if use_tools:
            kwargs.update(tools=TOOLS, tool_choice="auto")
        for attempt in range(retries + 1):
            try:
                return self.client.chat.completions.create(**kwargs)
            except (RateLimitError, APITimeoutError, APIConnectionError, InternalServerError) as err:
                if attempt == retries:
                    raise AgentError(f"Groq is busy or unreachable ({type(err).__name__}); try again shortly.") from err
                self.sleep(2 ** attempt * 2)
            except AuthenticationError as err:
                raise AgentError("Groq rejected the API key. Check the GROQ_API_KEY secret.") from err
            except NotFoundError as err:
                raise AgentError(f"Model '{self.model}' was not found.") from err
            except BadRequestError as err:
                # Groq answers 400 'tool_use_failed' when the model writes a malformed tool call
                if "tool_use_failed" in str(err) and attempt < retries:
                    continue
                raise AgentError(f"The request was rejected: {getattr(err, 'message', err)}") from err

    def run(self, question, use_tools=True):
        result = AgentResult(question)
        if not isinstance(question, str) or not question.strip():
            result.error = result.answer = "Please type a question."
            return result
        messages = [{"role": "system", "content": self.system_prompt},
                    {"role": "user", "content": question.strip()}]
        try:
            while result.rounds < self.max_rounds:
                result.rounds += 1
                msg = self._complete(messages, use_tools).choices[0].message
                calls = getattr(msg, "tool_calls", None) or []
                if not calls:
                    result.answer = (msg.content or "").strip()
                    return result
                messages.append({"role": "assistant", "content": msg.content or "",
                                 "tool_calls": [{"id": c.id, "type": "function",
                                                 "function": {"name": c.function.name,
                                                              "arguments": c.function.arguments}} for c in calls]})
                for c in calls:
                    output = execute_tool(c.function.name, c.function.arguments)
                    result.tool_calls.append(ToolCallRecord(c.function.name, c.function.arguments, output))
                    messages.append({"role": "tool", "tool_call_id": c.id, "content": json.dumps(output)})
            result.error = f"Stopped after {self.max_rounds} rounds without a final answer."
            result.answer = result.error
        except AgentError as err:
            result.error = result.answer = str(err)
        return result


def show(result):
    """Print the question, every tool call with its real result, and the answer."""
    print(f"Q: {result.question}")
    for i, call in enumerate(result.tool_calls, 1):
        print(f"  [tool {i}] {call.name}({call.arguments})")
        print(f"           -> {json.dumps(call.result)[:300]}")
    if not result.tool_calls:
        print("  [no tool called]")
    print(f"A: {result.answer}")
    print(f"   ({result.rounds} model round(s){', error' if result.error else ''})\n")
