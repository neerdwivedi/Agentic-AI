"""
AirWatch NCR chat assistant: OpenAI Python SDK + Chat Completions API.

Runs on Groq's free tier through its OpenAI-compatible endpoint, so the code is
plain OpenAI SDK code. To use OpenAI itself, set AIRWATCH_BASE_URL to
https://api.openai.com/v1 and use an OpenAI key and model.

Memory design (two layers):
  1. Pinned facts: short facts the user asks the assistant to keep
     (for example "I live in Dwarka"). They go into the system message on
     every request, so they are never forgotten.
  2. Conversation history with a TOKEN BUDGET: the newest messages are kept
     until the estimated token count would exceed the budget; older ones are
     left out of the request (they stay in the transcript).

Run as a terminal chat:  python airwatch_chat.py
Commands: /pin <fact>, /pins, /history, /save, /reset, /quit
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path

from openai import (APIConnectionError, APIStatusError, APITimeoutError, AuthenticationError,
                    BadRequestError, InternalServerError, NotFoundError, OpenAI,
                    PermissionDeniedError, RateLimitError)

HERE = Path(__file__).resolve().parent
BASE_URL = os.getenv("AIRWATCH_BASE_URL", "https://api.groq.com/openai/v1")
KEY_NAME = "GROQ_API_KEY"
PREFERRED_MODELS = ["llama-3.3-70b-versatile", "openai/gpt-oss-20b", "llama-3.1-8b-instant"]
MAX_INPUT_CHARS = 3000
TEMPORARY_ERRORS = (RateLimitError, APITimeoutError, APIConnectionError, InternalServerError)


class AirWatchError(Exception):
    """An error explained in plain words, safe to show to the user."""


# ---------------------------------------------------------------- setup
def load_api_key(name: str = KEY_NAME) -> str:
    """Colab Secrets first, then an environment variable. The key is never printed."""
    key = None
    try:
        from google.colab import userdata  # only exists inside Colab
        key = userdata.get(name)
    except Exception:
        pass
    key = key or os.getenv(name)
    if not key:
        raise AirWatchError(f"No API key found. In Colab add a secret named {name} and switch on "
                            f"notebook access; elsewhere set the {name} environment variable.")
    return key.strip()


def mask(key: str) -> str:
    return f"{key[:4]}...({len(key)} chars)"


def load_system_prompt(path: Path = HERE / "config" / "system_prompt.md") -> str:
    return path.read_text(encoding="utf-8").strip()


def make_client(api_key: str, base_url: str = BASE_URL) -> OpenAI:
    # The SDK's own retries are switched off so every retry is visible in call_chat().
    return OpenAI(api_key=api_key, base_url=base_url, timeout=45, max_retries=0)


def choose_model(client: OpenAI) -> str:
    available = {m.id for m in client.models.list().data}
    for name in PREFERRED_MODELS:
        if name in available:
            return name
    raise AirWatchError("None of the preferred models is available for this key.")


# ---------------------------------------------------------------- one API call
def validate_input(text) -> str:
    if not isinstance(text, str) or not text.strip():
        raise AirWatchError("Please type a question; the message was empty.")
    if len(text) > MAX_INPUT_CHARS:
        raise AirWatchError(f"The message is {len(text)} characters; the limit is {MAX_INPUT_CHARS}. "
                            "Please shorten it or split it.")
    return text.strip()


def _retry_after(err) -> float | None:
    """Seconds the server asked us to wait (Groq sends a retry-after header on 429)."""
    try:
        return float(err.response.headers.get("retry-after"))
    except Exception:
        return None


def call_chat(client, model, messages, temperature=0.3, max_tokens=700, retries=3, sleep=time.sleep):
    """Send one Chat Completions request and return (reply_text, usage).

    Temporary errors are retried (waiting as long as the server asks, or 1, 2, 4 s);
    permanent errors become an AirWatchError with a clear message.
    """
    for attempt in range(retries + 1):
        try:
            resp = client.chat.completions.create(model=model, messages=messages,
                                                  temperature=temperature, max_tokens=max_tokens)
            text = (resp.choices[0].message.content or "").strip()
            if not text:
                raise AirWatchError("The model returned an empty reply. Please try again.")
            return text, getattr(resp, "usage", None)
        except TEMPORARY_ERRORS as err:
            if attempt == retries:
                raise AirWatchError(f"The service is busy or unreachable ({type(err).__name__}) "
                                    f"after {retries} retries. Try again in a minute.") from err
            wait = _retry_after(err) or 2 ** attempt
            print(f"  [retry {attempt + 1}/{retries}] {type(err).__name__}; waiting {wait:g} s")
            sleep(wait)
        except AuthenticationError as err:
            raise AirWatchError(f"The API key was rejected. Check the {KEY_NAME} secret.") from err
        except PermissionDeniedError as err:
            raise AirWatchError("This key is not allowed to use that model or endpoint.") from err
        except NotFoundError as err:
            raise AirWatchError(f"Model '{model}' was not found. Check the model name.") from err
        except BadRequestError as err:
            raise AirWatchError(f"The request was rejected as invalid: {err.message}") from err
        except APIStatusError as err:
            raise AirWatchError(f"Unexpected API error (HTTP {err.status_code}).") from err


# ---------------------------------------------------------------- conversation
def estimate_tokens(text: str) -> int:
    """Rough estimate: about 4 characters per token for English text."""
    return max(1, len(text) // 4)


@dataclass
class ChatSession:
    client: object
    model: str
    system_prompt: str
    token_budget: int = 1500          # tokens of history sent with each request
    pins: list = field(default_factory=list)
    transcript: list = field(default_factory=list)   # everything ever said

    def system_message(self) -> dict:
        content = self.system_prompt
        if self.pins:
            content += "\n\nFacts the user asked you to remember:\n" + "\n".join(f"- {p}" for p in self.pins)
        return {"role": "system", "content": content}

    def window(self) -> list:
        """Newest messages that fit in the token budget (always whole user/assistant pairs)."""
        kept, used = [], 0
        pairs = [self.transcript[i:i + 2] for i in range(0, len(self.transcript), 2)]
        for pair in reversed(pairs):
            cost = sum(estimate_tokens(m["content"]) for m in pair)
            if used + cost > self.token_budget:
                break
            kept = pair + kept
            used += cost
        return kept

    def build_messages(self, user_text: str) -> list:
        return [self.system_message(), *self.window(), {"role": "user", "content": user_text}]

    def ask(self, text: str, **kwargs) -> str:
        user_text = validate_input(text)
        reply, _ = call_chat(self.client, self.model, self.build_messages(user_text), **kwargs)
        # stored only after a successful call, so a failed request leaves no half pair
        self.transcript += [{"role": "user", "content": user_text},
                            {"role": "assistant", "content": reply}]
        return reply

    def pin(self, fact: str) -> None:
        self.pins.append(validate_input(fact))

    def reset(self, keep_pins: bool = False) -> None:
        self.transcript.clear()
        if not keep_pins:
            self.pins.clear()

    def show_history(self) -> str:
        sent = len(self.window())
        lines = [f"{len(self.transcript)} messages in transcript, {sent} inside the token budget, "
                 f"{len(self.pins)} pinned facts"]
        for i, m in enumerate(self.transcript):
            mark = "  " if i < len(self.transcript) - sent else "> "
            lines.append(f"{mark}{m['role']:<9} {m['content'][:80]!r}")
        return "\n".join(lines)

    def save(self, path) -> Path:
        path = Path(path)
        path.write_text(json.dumps({"model": self.model, "pins": self.pins,
                                    "transcript": self.transcript}, indent=2), encoding="utf-8")
        return path


def single_turn(client, model, system_prompt, question, **kwargs) -> str:
    """One question, no history: nothing is remembered afterwards."""
    messages = [{"role": "system", "content": system_prompt},
                {"role": "user", "content": validate_input(question)}]
    return call_chat(client, model, messages, **kwargs)[0]


# ---------------------------------------------------------------- terminal chat
def main():
    key = load_api_key()
    client = make_client(key)
    model = choose_model(client)
    print(f"AirWatch NCR | key {mask(key)} | model {model}")
    print("Commands: /pin <fact>, /pins, /history, /save, /reset, /quit")
    session = ChatSession(client, model, load_system_prompt())
    while True:
        try:
            text = input("\nYou: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        try:
            if text == "/quit":
                break
            elif text.startswith("/pin "):
                session.pin(text[5:]); print("Pinned.")
            elif text == "/pins":
                print("\n".join(session.pins) or "No pinned facts.")
            elif text == "/history":
                print(session.show_history())
            elif text == "/save":
                print("Saved to", session.save(HERE / "conversation.json"))
            elif text == "/reset":
                session.reset(); print("Memory cleared.")
            else:
                print("\nAirWatch:", session.ask(text))
        except AirWatchError as err:
            print("Problem:", err)


if __name__ == "__main__":
    main()
