# Lab 2: OpenAI API Integration with Python for Chat Completions

**AirWatch NCR: an air quality assistant built with the OpenAI Python SDK**

| | |
|---|---|
| Student | Neer Dwivedi |
| Registration number | 24215217 |
| Programme | B.Sc. Data Science and AI, VI Semester |
| Course | BDA403-6N Agentic AI, Lab 2 |
| LLM service | Groq free tier through its OpenAI-compatible endpoint |
| Model | `llama-3.3-70b-versatile` (first available from a preference list) |

---

## 1. Objectives

- Call an LLM from Python with the **OpenAI SDK** and the **Chat Completions API**.
- Keep the API key out of the code with **Google Colab Secrets** or an environment variable.
- Support **single-turn** questions and **multi-turn** conversations with **memory**.
- Handle errors (bad input, invalid key, unknown model, rate limits, timeouts) without crashing.
- Test the assistant and compare its answers with correct reference values.

The assistant continues AirWatch NCR from Lab 1: it explains Delhi NCR air quality readings and calculates the Indian AQI.

**Why Groq with the OpenAI SDK?** Groq exposes an OpenAI-compatible API, so the code is the standard `openai` package and `client.chat.completions.create()`, but it runs on a free key. Switching to OpenAI only needs `AIRWATCH_BASE_URL=https://api.openai.com/v1`, an OpenAI key and an OpenAI model name.

## 2. Folder contents

| Path | What it is |
|---|---|
| `Lab02_AirWatch_Chat.ipynb` | Colab notebook with all tests (and outputs once run) |
| `airwatch_chat.py` | The assistant as a module; also a terminal chat (`python airwatch_chat.py`) |
| `config/system_prompt.md` | Persona, AQI method, rules and constraints |
| `tests/test_airwatch_chat.py` | 20 offline unit tests with a fake client (no key needed) |
| `screenshots/` | Screenshots of the run |
| `requirements.txt`, `.env.example`, `.gitignore` | Setup; `.env` is ignored so a key cannot be committed |

## 3. Implementation

### 3.1 Credentials
`load_api_key()` reads `GROQ_API_KEY` from Colab Secrets and falls back to an environment variable. When both are missing, it raises an `AirWatchError` explaining how to add the key. `mask()` prints only the first 4 characters and the length, so the key never appears in outputs or screenshots.

### 3.2 Client and model
`make_client()` creates `OpenAI(api_key, base_url, timeout=45, max_retries=0)`. The SDK's automatic retries are off, so every retry happens in my own code where it is visible. `choose_model()` lists the models the key can use and picks the first one from a preference list.

### 3.3 Single-turn
`single_turn()` sends the system prompt and one user message. Nothing is stored, so a follow-up question has no context (Test 3).

### 3.4 Multi-turn memory: pinned facts + token budget
The model itself is stateless; memory is whatever the program sends with each request. `ChatSession` uses two layers:

```
system message  = system prompt + pinned facts        (always sent)
history window  = newest user/assistant pairs that fit in token_budget
request         = [system message] + [history window] + [new question]
```

- **Pinned facts** (`pin()`) are things that must never be forgotten, such as where the user lives.
- **Token budget**: history is counted in estimated tokens (about 4 characters per token). Pairs are added from newest to oldest until the budget would be exceeded. This controls cost better than counting turns, because one long answer can cost as much as five short ones.
- The full **transcript** is kept for `show_history()` and `save()` (JSON export), even for messages that no longer fit in the window.
- A question and answer are stored only after a successful call, so a failed request never leaves a question without an answer.

### 3.5 Error handling
`validate_input()` rejects empty, non-text and over-long input (3,000 characters) before any API call. `call_chat()` then sorts errors:

| Group | Exceptions | Handling |
|---|---|---|
| Temporary | `RateLimitError`, `APITimeoutError`, `APIConnectionError`, `InternalServerError` | Retried up to 3 times. On a 429 it waits as long as the server's `retry-after` header says; otherwise 1, 2, 4 seconds |
| Permanent | `AuthenticationError`, `PermissionDeniedError`, `NotFoundError`, `BadRequestError`, other HTTP errors | Not retried; turned into an `AirWatchError` that says what to fix |

If the model sends back an empty reply, the user is told so and can ask again.

## 4. How to run

**Google Colab**
1. Create a free key at [console.groq.com/keys](https://console.groq.com/keys).
2. In Colab, click the key icon, add a secret `GROQ_API_KEY`, paste the key and switch on **Notebook access**.
3. Open `Lab02_AirWatch_Chat.ipynb`, set `GITHUB_USER` in the first code cell, then Runtime → Run all.
4. For a live chat, set `RUN_CHAT = True` in the last cell.

**Local terminal**
```bash
pip install -r requirements.txt
export GROQ_API_KEY=your_key            # Windows: set GROQ_API_KEY=your_key
python airwatch_chat.py                 # /pin <fact>, /pins, /history, /save, /reset, /quit
python -m pytest -q tests               # 20 offline tests
```

## 5. Test results

Correct answers come from the CPCB formula (`reference_aqi()` in the notebook).

| Test | What it checks | Correct / expected | Observed | Verdict |
|---|---|---|---|---|
| 1 | Single-turn concept (why November is worse) | Inversion, low wind, stubble burning, festival and traffic emissions | | |
| 2 | Single-turn calculation, ITO PM2.5 152, PM10 298 | Sub-indices 325 and 248, AQI 325 Very Poor, PM2.5 dominant | | |
| 3 | Single-turn has no memory | Says no readings were given | | |
| 4a | Multi-turn calculation, PM2.5 74, PM10 160 | Sub-indices 147 and 140, AQI 147 Moderate | | |
| 4b | Uses pinned fact and previous answer | Advice for an 8 am walk in Noida at AQI 147 | | |
| 4c | Recall | Noida Sector 62 and AQI 147 | | |
| 5a | Fact only in old history, budget 120 tokens | Does not know the station (dropped from window) | | |
| 5b | Same fact pinned | Dwarka Sector 8 | | |
| 6 | Off-topic (poem about cricket) | Politely declines | | |
| 7 | Empty, too long, unknown model, invalid key | Four clear messages, memory unchanged | | |
| Unit tests | Memory, budget, pins, retries, error mapping | 20 passed | | |

## 6. Observations

> Write these after the run. Useful things to look at: was the arithmetic in Tests 2 and 4a right, did the model admit it did not know in 5a or did it guess, how long the replies were, and whether any request hit the rate limit.

## 7. Learning outcomes

- The Chat Completions request is a list of messages with `system`, `user` and `assistant` roles, plus parameters such as `model`, `temperature` and `max_tokens`.
- The model does not remember anything between requests. Memory is a design choice in the program, and it has a cost: every remembered message is sent (and paid for in tokens) again.
- A token budget and pinned facts solve two different problems: the budget controls cost, the pins protect the few facts that must not be lost.
- Temporary errors should be retried with a wait; permanent errors should fail fast with a message that says what to fix.
- Credentials belong in secrets or environment variables, never in code, outputs or screenshots.
