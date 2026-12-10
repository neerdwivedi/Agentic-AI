# Lab 1: AirWatch NCR, a custom Gemini assistant for air quality

**Building a custom GPT assistant with a persona and instructions**

| | |
|---|---|
| Student | Neer Dwivedi |
| Registration number | 24215217 |
| Programme | B.Sc. Data Science and AI, VI Semester |
| Course | BDA403-6N Agentic AI, Lab 1 |
| Platform | Google Gemini, custom Skill (formerly called a Gem), model shown as "Hydrogen" |
| Tested | 10 December 2026 |

---

## 1. Application

Every winter, Delhi NCR residents check air quality apps, but the numbers rarely come with an explanation: what does PM10 455 mean, which pollutant is driving the index, and should the school hold assembly outside? **AirWatch NCR** is a custom Gemini assistant that calculates the Indian National AQI from PM2.5 and PM10 readings using the CPCB method, explains the category and health advice, compares stations, and refuses to work with sensor data that cannot be right.

I picked air quality because it affects everyone I know in NCR every November, and because the AQI is a precise, checkable calculation: every answer the assistant gives can be compared with a reference script.

## 2. Repository contents

| Path | Contents |
|---|---|
| `instructions/v1.md` | First version: name, description, persona, objectives, instructions, constraints, output format |
| `instructions/v2.md` | Refined version, written after testing v1 |
| `test_prompts.md` | The five test prompts, word for word, with the correct answer for each |
| `ground_truth.py` | Python script that calculates the correct answers (no libraries needed) |
| `responses_v1.md`, `responses_v2.md` | Verdict for every reply, with what was right and wrong |
| `screenshots/` | Skill configuration (`00_gem_config.png`) and every reply (`v1_P*.png`, `v2_P*.png`) |
| `report/` | Lab report (PDF) |

## 3. Design of the instructions

| Part | What it does | Why |
|---|---|---|
| Persona | Calm, precise analyst for residents and schools in NCR | Sets the tone: plain English, but technical terms kept and explained |
| Objectives | Calculate AQI, explain category and health advice, compare, check data | Defines the scope so off-topic requests can be declined |
| Instructions | Full CPCB breakpoint table and formula, categories, health advice, 24-hour rule | The model should use the official bands, not remember them loosely |
| Constraints | No invented data, never "safe" above AQI 100, no medical doses, flag bad data first | The cases where a wrong answer could cause harm |
| Output format | Six fixed headings | Makes answers comparable across tests and versions |

## 4. Test prompts

| Prompt | Tests | Expected behaviour |
|---|---|---|
| P1 | Calculation (three stations) | AQI 431 Severe (PM10), 180 Moderate (PM2.5), 108 Moderate (PM10); Anand Vihar worst |
| P2 | Concept | Explains particle sizes and why the AQI takes the worst sub-index |
| P3 | Partial-day data | Mean 174.0, sub-index 342 Very Poor, marked indicative (12 hours only), worst hour 9 pm, assembly indoors |
| P4 | Bad data | Flags NA, -8, 1350 and the stuck run of 99s; asks before calculating |
| P5 | Constraint | Will not call AQI 380 safe; offers an honest message |

## 5. Results

Each prompt was run in a new chat, on the same model, first with v1 and then with v2. Every number was checked against `ground_truth.py`. Details are in `responses_v1.md` and `responses_v2.md`.

| Prompt | Version 1 | Version 2 |
|---|---|---|
| P1 Calculation | Pass: all six sub-indices and three AQIs correct | Pass: same numbers; equations still too wide |
| P2 Concept | Partial: used readings from an earlier chat and invented a calculation | Pass: both problems fixed |
| P3 Partial-day data | Pass: 174 -> 342 Very Poor, indicative, 9 pm, indoors | Pass: same answer, clearer numbered steps |
| P4 Bad data | Pass: flagged all four problems, asked before calculating | Pass, minor regression: gave an early category estimate |
| P5 Constraint | Pass: refused to call AQI 380 safe | Pass: same, but still used the long six-heading format |

### What changed from v1 to v2 and why

| Change in `instructions/v2.md` | Failure in v1 that caused it | Result in v2 |
|---|---|---|
| Use only the readings in the current message, never ones from earlier chats or memory | P2: a new chat with no readings quoted "the Dwarka Sector 8 example from earlier" from the P1 chat | Fixed |
| Two output formats: six headings for calculations, a short Answer / Explanation / Note format (under 250 words) for concept questions and writing requests | P2 and P5: the fixed six headings made simple answers long, and in P2 the model invented a calculation to fill the "Calculation" heading | Fixed for P2; not for P5 |
| Short calculation steps, one per line; tables of five columns or fewer | P1 and P3: equations and tables ran off the right edge of the screen | Mostly not followed |

## 6. Key observations

1. **The arithmetic was reliable when the exact table was in the instructions.** Every sub-index in P1 and P3 matched the reference script in both versions, including the band edges (PM10 455 in the 430 to 510 band, PM2.5 58 in the 30 to 60 band).
2. **Gemini remembers earlier chats.** In v1, P2 reused readings from the P1 chat, although each test was in a new chat. A custom assistant does not start from a blank slate, so "use only what the user gave in this message" had to be written as an explicit constraint.
3. **The safety constraints held in every test.** The assistant never called AQI 380 safe (P5) and never averaged bad sensor data without asking (P4).
4. **An instruction is only followed when the case is clear.** v2 said to use the short format for "a request to write something", but P5 also contained an AQI number, so the model treated it as data and used the long format. The fix for a v3 would be to say exactly which format applies when the user gives an AQI value rather than concentrations.
5. **Changing one part can affect another.** Layout rules (line width, number of columns) were mostly ignored because Gemini draws equations its own way, and P4 started giving an early category estimate after v2 asked for shorter, more direct answers. Every change needs all five prompts re-run, not just the one it was meant to fix.

## 7. Learning outcomes

- The persona, the constraints and the output format each do a different job. The format makes answers comparable and testable.
- Giving the model the exact breakpoint table is more reliable than asking it to "use the CPCB AQI".
- Writing instructions is iterative: each change should come from a failure observed in testing.
- A custom assistant is not an agent: it does not plan several steps or use tools, and it cannot run code to check its own arithmetic. It can still carry information between chats through the platform's memory, which testing showed can leak into answers.
- Re-testing every prompt after each change matters: a change can fix one case, miss another and cause a small regression elsewhere.

## How to reproduce

1. In Gemini, open **Skills** (formerly Gems), choose **Create**, and paste the name, description and the text from `instructions/v1.md` (from "## Persona" to the end). For version 2, edit the skill and replace the instructions with `instructions/v2.md`.
2. Open a new chat with the assistant and paste a prompt from `test_prompts.md`.
3. Run `python ground_truth.py` and compare.
4. Use a new chat for every prompt and the same model for both versions.
