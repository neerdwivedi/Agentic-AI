# LCA Activity 2: Build Your Own Intelligent AI Agent Using a Free API

**AirWatch NCR: an air quality agent with function calling on Groq and Semantic Kernel**

| | |
|---|---|
| Student | Neer Dwivedi |
| Registration number | 24215217 |
| Programme | B.Sc. Data Science and AI, VI Semester |
| Course | BDA403-6N Agentic AI, LCA Activity 2 (CO2) |
| LLM service | Groq free tier, OpenAI-compatible API, `llama-3.3-70b-versatile` |
| Report | `report/` (PDF) |

---

## 1. Application and objective

People in Delhi NCR ask practical questions about air quality: "PM2.5 was 142 today, how bad is that?", "Is it OK for the kids to play football?", "Which area was worse?". Answering them needs the CPCB AQI formula, averaging, comparison and a decision rule. LLMs are good at understanding the question but unreliable at the arithmetic.

**AirWatch NCR** splits the work: the LLM understands the question and chooses which function to call; Python functions do every calculation; the LLM then writes the answer from the real results.

## 2. Architecture

![Architecture](architecture.png)

- **Part A (Activities 1 to 3, 5):** `airwatch_agent.py`. The agent sends the question plus four JSON schemas to Groq. If the model returns `tool_calls`, `execute_tool()` runs the matching Python function and the result goes back as a `tool` message. This repeats (at most 5 rounds) until the model gives a final answer.
- **Part B (Activity 4):** `airwatch_kernel.py`. The same functions registered as a Semantic Kernel plugin, run with `kernel.invoke()`, then a semantic function (a prompt template on Groq) turns the numbers into a notice for parents.

## 3. Native functions and JSON schemas

| Function | Parameters | Returns |
|---|---|---|
| `calculate_aqi` | `pm25`, `pm10` (24-hour averages, ug/m3) | Sub-indices with working, AQI, category, dominant pollutant |
| `average_readings` | `values` (hourly list), `pollutant` | Mean, min, max, hour of the peak, and whether there are enough hours (16) for an official daily value |
| `compare_locations` | `locations` (list of name and AQI) | Ranking, worst, best, difference |
| `activity_advice` | `aqi`, `activity` (enum), `sensitive` | Decision (go ahead, limit, move indoors, avoid) and advice |

The schemas are in `airwatch_tools.TOOLS`. `activity` and `pollutant` use `enum`, so the model can only choose valid values. A test checks that every schema's parameters match the Python function's signature.

**AQI formula (CPCB):** sub-index = (IHi - ILo) / (BHi - BLo) x (C - BLo) + ILo for the band [BLo, BHi] that contains the concentration C; the AQI is the higher of the PM2.5 and PM10 sub-indices.

**Validation and exceptions:**
- Every number is checked: text, true/false, NaN, negative and impossible values (above 2,000 ug/m3) are rejected with a clear message.
- `execute_tool()` never raises. An unknown function, invalid JSON arguments, wrong argument names or a `ValueError` all come back to the model as `{"error": "..."}`, so it can explain the problem to the user.
- API errors: rate limits, timeouts and server errors are retried with a wait; an invalid key, an unknown model or a rejected request become a plain-language `AgentError`. Groq's `tool_use_failed` (a malformed tool call by the model) is retried once.
- The loop stops after 5 rounds, so a model that keeps calling tools cannot run forever.

## 4. How to run

1. Get a free key at [console.groq.com/keys](https://console.groq.com/keys).
2. In Colab, add a secret `GROQ_API_KEY` (key icon) and switch on notebook access.
3. Open `LCA2_AirWatch_Agent.ipynb`, set `GITHUB_USER` in the first code cell, and choose Runtime → Run all.

Offline tests (no key): `pip install -r requirements.txt` then `python -m pytest -q tests` (30 tests).

## 5. Test results (Activity 5)

Correct values are from the native functions (checked by hand for the first two).

| # | Scenario | Query | Expected | Observed | Verdict |
|---|---|---|---|---|---|
| 1 | Single function | Rohini, PM2.5 142, PM10 260 | `calculate_aqi` → 317 Very Poor (PM2.5 317, PM10 210) | | |
| 2 | Multiple functions | Anand Vihar vs Noida, and a walk for a grandmother with asthma | `calculate_aqi` x2 → 431 and 108, `compare_locations` → difference 323, `activity_advice` → go ahead, keep it short | | |
| 3 | Invalid numerical input | PM2.5 -40, PM10 "abc" | Error explained, no AQI given | | |
| 4 | Missing information | "AQI in Gurugram right now?" | Asks for readings, no tool called | | |
| 5 | Outside functionality | Book an Uber | Declines politely, no tool called | | |
| Extra | Same as Test 1 without tools | | Compare the model's own arithmetic with 317 | | |
| Extra | Invalid API key | | "Groq rejected the API key" | | |
| Sample | School football, hourly PM2.5 + PM10 265, child with asthma | `average_readings` → 137.2, `calculate_aqi` → 313 Very Poor, `activity_advice` → avoid | | |

## 6. Observations and areas for improvement

> Fill in after the run. Points worth checking: which tools the model chose and in what order, whether it ever did arithmetic itself, how it handled "abc" (the schema says number, so it may not even call the tool), and how the no-tools answer compared with 317.

## 7. Critical thinking and reflection (Activity 6)

**How does your AI agent differ from a conventional chatbot?**
A chatbot answers from what the model has learned, including arithmetic it does "in its head". This agent can act: it decides that a calculation is needed, chooses the right function, gets a real result from Python, and builds the answer on it. It can also chain steps (average hourly readings, then calculate the AQI, then decide about an activity) without being told the order.

**How does the LLM identify the appropriate function?**
With every request it receives the list of tools: each function's name, description and JSON schema of parameters. It matches the user's request against those descriptions and returns the name and arguments of the function it thinks fits. Clear descriptions matter: `average_readings` says "use this before calculate_aqi when the user gives hourly values", and that sentence is what makes the model chain them correctly.

**Does the LLM execute Python functions directly?**
No. The model only returns a structured request (function name and JSON arguments). My code checks the request, runs the Python function and sends the result back as a `tool` message. The model never has access to the Python environment.

**What happens when an incorrect function is selected?**
If the name does not exist, `execute_tool()` returns an error listing the available functions. If the arguments are wrong or invalid, the function's validation returns an error message. Either way the error goes back to the model, which can correct the call or explain the problem. If the model picks a valid but unsuitable function (for example `compare_locations` with one location), the validation still stops it. A wrong but valid choice would only be caught by checking the trace, which is why the notebook prints every tool call.

**How does Semantic Kernel improve code reusability?**
The functions are registered once as a plugin and can then be called by name through `kernel.invoke()`, combined with prompt-based functions, given to an AI service for automatic calling, or reused in other projects, without rewriting them. The kernel also manages the AI service, so the semantic function does not need its own API code.

**What is the difference between native and semantic functions?**
A native function is ordinary Python code: deterministic, exact and free to run (the AQI calculation). A semantic function is a prompt template sent to an LLM: good at language (writing the parents' notice), but not guaranteed to be exact, and it costs an API call. The report uses native functions for every number and the semantic function only to explain them.

**How can your agent be made more reliable?**
Use `enum` and ranges in the schemas, validate every argument in code, keep the temperature at 0, tell the model in the system prompt to always use tools for numbers, limit the number of rounds, log every tool call, and test with fixed cases where the correct answer is known. A final step could also check that every number in the answer appears in a tool result.

**What limitations did you observe while using the free API?**
> Fill in from the run, for example: rate limits (requests and tokens per minute), the model occasionally writing a malformed tool call (`tool_use_failed`), differences between models in how well they call tools, and response time.

## 8. Files

| File | Contents |
|---|---|
| `LCA2_AirWatch_Agent.ipynb` | Colab notebook, all activities |
| `airwatch_tools.py` | Native functions, JSON schemas, `execute_tool()` |
| `airwatch_agent.py` | Groq connection, agent loop, error handling |
| `airwatch_kernel.py` | Semantic Kernel plugin, semantic function, bulletin |
| `tests/test_offline.py` | 30 offline tests (fake client, no key) |
| `architecture.png` (`.dot`) | Architecture diagram |
| `screenshots/` | Output screenshots |
| `report/` | PDF report |

No API key is stored in this repository; it is read from Colab Secrets.
