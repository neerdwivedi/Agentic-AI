# Lab 5: AutoGen Multi-Agent System with Group Chat Collaboration

Neer Dwivedi (24215217) · B.Sc. Data Science and AI, VI Semester · BDA403-6N Agentic AI

## Objective

Build a team of AI agents in Microsoft AutoGen that collaborate in a group chat on one task. Each agent has its own persona and instructions, the team uses a free-tier LLM, the conversation ends in a controlled way (termination conditions and limits), the user gets one consolidated answer, and errors are handled.

## The application

**AirWatch NCR advisory team.** A school, a resident welfare association or a parent asks a question such as "Should the school near ITO hold assembly outdoors?" or "Write an advisory for elderly walkers in Gurugram". The team reads real hourly data from five Delhi NCR monitoring stations (1 to 14 November 2026), works out the daily AQI (CPCB method), trends and sensor faults, decides what each group of people should do, writes an advisory, and checks it before the user sees it.

It continues the AirWatch NCR application from my earlier labs. The idea behind the team design: a single LLM asked for an air quality advisory will happily write numbers it never looked up. Here, every number comes from a tool, and a separate Reviewer uses a tool to prove it.

## Agents and personas

| Agent | Persona and job | Tools | Can end the chat |
|---|---|---|---|
| **Analyst** | Air quality data analyst. Maps places to stations, fetches daily AQI, trends and sensor faults. Starts with `DATA READY` or `INSUFFICIENT INPUT`. Never calculates numbers itself. | `list_stations`, `daily_aqi`, `trend_summary`, `sensor_faults` | Yes, with `INSUFFICIENT INPUT` |
| **HealthAdvisor** | Public health advisor. Identifies the audience (children, elderly, asthma) and turns the AQI into decisions. No medicine advice; never calls air "safe" above AQI 100. | `activity_advice` | No |
| **Writer** | Report writer. One advisory: headline, table, explanation, advice, sensor-fault note if needed, fixed Source line. Copies numbers, never invents new ones, respects the word limit. | none | No |
| **Reviewer** | Quality reviewer. Always runs `check_draft`, then checks the content against the request. Starts with `APPROVE` or `REVISE` with a list of problems. | `check_draft` | Yes, with `APPROVE` |

Full system instructions: [`agents/personas.py`](agents/personas.py).

## Architecture

![Architecture](docs/architecture.png)

- **Group chat:** `RoundRobinGroupChat`. The workflow has a natural fixed order (data, then advice, then writing, then review), so the agents simply take turns. If the Reviewer says REVISE, the next round starts: the Analyst fetches more data only if the Reviewer asked for it (otherwise it says "no new data needed"), the HealthAdvisor changes the advice only if it was criticised, and the Writer sends a complete corrected advisory.
- **Tool-using agents:** AutoGen `AssistantAgent` with Python functions as tools, `reflect_on_tool_use=True` (after the tools run, the agent writes its message from the real results) and `max_tool_iterations` so the Analyst can make several rounds of tool calls in one turn.
- **Shared Board:** every number a data tool returns is recorded on a shared `Board`, and a small subclass of `AssistantAgent` (`DraftRecordingAgent`) records each draft the Writer produces. The Reviewer's `check_draft` tool reads the latest draft from the Board and checks it: word count against the limit, the Source line, a sensor-fault note when faults were found, and **any number in the draft that no tool ever returned**.
- **LLM:** Groq free tier through AutoGen's `OpenAIChatCompletionClient` (OpenAI-compatible endpoint), `llama-3.3-70b-versatile`, temperature 0.2.
- **Consolidated response:** `consolidate()` gives the user one answer: the approved advisory; or the Analyst's explanation of what is missing; or, if a limit stopped the chat, the latest draft clearly marked as unchecked with the last review.

## Termination conditions

Combined with `|`, so the first one met ends the chat:

1. `FunctionalTermination(approved)`: the Reviewer's message **starts** with APPROVE.
2. `FunctionalTermination(insufficient)`: the Analyst's message **starts** with INSUFFICIENT INPUT.
3. `MaxMessageTermination(16)`: limit on the number of messages (changeable per run).
4. `TimeoutTermination(600)`: limit on time, because free-tier rate limits can add waiting.

The keyword conditions check the first line of the message, not "the word appears anywhere", so a REVISE message that says "I cannot approve this yet" does not end the chat.

## Error handling

| Problem | What happens |
|---|---|
| Unknown place (e.g. Faridabad), dates outside 1 to 14 November, bad date format | The data tool returns an error message; the Analyst replies INSUFFICIENT INPUT and the chat stops |
| Invalid tool arguments (AQI 900, an activity that is not in the list) | The tool returns an error instead of raising, so the agent can correct itself |
| Draft with invented numbers, too long, no Source line, sensor faults not mentioned | `check_draft` lists the problems; the Reviewer sends REVISE |
| Endless revising | `MaxMessageTermination` and `TimeoutTermination`; the user still gets the latest draft, marked as unchecked |
| Rate limit (HTTP 429) or timeout from Groq | The client waits and retries up to 6 times; anything still failing is caught in `run_task()` and reported as status `error` |
| Empty task | Rejected before the team starts |
| API key | Read from Colab Secrets or the `GROQ_API_KEY` environment variable; only the first 4 characters are printed |

## Files

```
Lab05-AutoGen-MultiAgent-GroupChat/
├── Lab05_AirWatch_MultiAgent.ipynb   Colab notebook: setup, five tests, summary, offline tests
├── advisory_team.py                  model client, agents, team, termination, run, consolidate, logs
├── airwatch_tools.py                 data tools, activity_advice, check_draft, shared Board
├── agents/personas.py                personas and system instructions
├── tests/test_team_offline.py        18 offline tests (scripted model replies, real tools)
├── data/                             ncr_air_quality.csv and its generator
├── logs/                             conversation log of each test
├── screenshots/                      screenshots of the live run
├── docs/architecture.png (.dot)      architecture diagram
└── requirements.txt
```

## Installation, configuration and execution

**Google Colab**
1. Get a free API key at [console.groq.com/keys](https://console.groq.com/keys).
2. In Colab, open Secrets (key icon), add `GROQ_API_KEY` and switch on notebook access.
3. Open `Lab05_AirWatch_MultiAgent.ipynb`, set `GITHUB_USER` in the first code cell, and choose Runtime → Run all. The first cell clones the repository and installs `requirements.txt`. The last cell downloads the logs as a zip.
4. If Groq reports a daily token limit, change `MODEL` in the second cell (alternatives are noted there).

**Local**
```bash
pip install -r requirements.txt
export GROQ_API_KEY=...             # Windows: set GROQ_API_KEY=...
python -m pytest -q tests           # offline, no key needed
jupyter notebook Lab05_AirWatch_MultiAgent.ipynb
```

## Test scenarios

Correct values come from the data tools (and match the AirWatch API in Lab 3).

| # | Scenario | Task | What should happen |
|---|---|---|---|
| 1 | Simple | Air quality at ITO on 5 November 2026; assembly outdoors? | Analyst: AQI 360, Very Poor, no sensor faults. Advisor: school assembly, sensitive → avoid. Approved in one round |
| 2 | Complex | Noida vs Dwarka over 1 to 14 November, trends, outdoor sports next week | Analyst calls `daily_aqi`, `trend_summary` and `sensor_faults` for both. Noida mean 281 and getting worse (+7.4 AQI a day, p = 0.0005); Dwarka mean 285 and improving (-7.5 a day, p = 0.0001). Sports moved indoors / avoided for children |
| 3 | Feedback and refinement | Gurugram advisory for elderly walkers, under 70 words | Gurugram had 12 faulty readings (10 stuck, 1 negative, 1 spike) and one day not reported. A table plus advice rarely fits 70 words on the first try, and the fault note is required, so `check_draft` should trigger REVISE and a corrected second draft |
| 4 | Invalid input | AQI in Faridabad last weekend | Faridabad is not a station and "last weekend" is not in the data: INSUFFICIENT INPUT, chat ends after the Analyst |
| 5 | Termination | Test 2 task with a 4-message limit | Stops after the Writer; final response says the draft was not reviewed and shows it |

## Test results (live run)

> Fill in from the notebook's summary table and logs after the run.

| # | Status | Chat messages | Tool calls | Revisions | Time (s) | Observations |
|---|---|---|---|---|---|---|
| 1 | | | | | | |
| 2 | | | | | | |
| 3 | | | | | | |
| 4 | | | | | | |
| 5 | | | | | | |

**Offline tests:** `tests/test_team_offline.py` runs the real group chat and real tools with scripted model replies (`ReplayChatCompletionClient`): the tools and their error messages, Gurugram's faults and skipped day, the trends, `check_draft` finding an invented number, approval in one round, a REVISE round followed by approval, INSUFFICIENT INPUT, the message limit with an unchecked draft, a model failure reported as an error, an empty task, and log saving. 18 passed.

## Reflection

> These are starting points; edit them with what you actually saw in the run.

**How does a multi-agent group chat improve on a single agent here?**
It separates jobs that a single prompt tends to blur. The Analyst only fetches and reports data, the HealthAdvisor only decides, the Writer only writes, and the Reviewer only checks. Each persona is short and focused, so it is easier to follow, and a mistake by one agent (an invented number, a missing fault note) can be caught by another before the user sees it.

**Why do personas and system instructions matter?**
They define what each agent may and may not do: the Analyst must not calculate, the Writer must not add numbers, the Reviewer must call `check_draft` before deciding. They also define the protocol words (DATA READY, INSUFFICIENT INPUT, APPROVE, REVISE) that the termination conditions depend on, so a small change in wording can change when the chat stops.

**Why are termination conditions and a message limit needed?**
Without them, a disagreement between Writer and Reviewer could go on until the free-tier quota runs out. The keyword conditions end the chat as soon as the job is done (APPROVE) or impossible (INSUFFICIENT INPUT); the message and time limits are safety nets, and Test 5 shows that even then the user gets an honest answer.

**Why give the Reviewer a tool instead of only instructions?**
LLMs are poor at counting words and at noticing that a number was never in the data. `check_draft` does these checks in Python, exactly, using the numbers the data tools actually returned, so the Reviewer's decision rests on facts rather than impressions.

**What was hard, and what would I improve?**
Getting the Reviewer to see the Writer's draft without copying the whole text into a tool argument: I solved it with a shared Board and an agent subclass that records each draft. Round-robin also makes the Analyst and HealthAdvisor speak in every round even when nothing changed. Improvements: a `SelectorGroupChat` that sends REVISE feedback straight to the Writer, real CPCB data, a human approval step (`UserProxyAgent`) before an advisory is sent to parents, and an advisory in Hindi.

## Security

No API key is in the repository or in the notebook outputs. Keys come from Colab Secrets or environment variables.
