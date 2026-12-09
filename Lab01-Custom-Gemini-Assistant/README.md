# Lab 1: AirWatch NCR, a custom Gemini assistant for air quality

**Building a custom GPT assistant with a persona and instructions**

| | |
|---|---|
| Student | Neer Dwivedi |
| Registration number | 24215217 |
| Programme | B.Sc. Data Science and AI, VI Semester |
| Course | BDA403-6N Agentic AI, Lab 1 |
| Platform | Google Gemini, custom Gem (Skill) |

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
| `screenshots/` | Configuration and response screenshots |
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

> Fill in after testing. Mark each answer Pass, Partial or Fail against `ground_truth.py` and note exactly what was wrong.

| Prompt | Version 1 | Version 2 |
|---|---|---|
| P1 Calculation | | |
| P2 Concept | | |
| P3 Partial-day data | | |
| P4 Bad data | | |
| P5 Constraint | | |

### What changed from v1 to v2 and why

> List each change in `instructions/v2.md` with the failure that caused it.

## 6. Key observations

> Write 3 to 4 points from your own testing. Things worth looking for: did the arithmetic match the reference, did it use the right band at the edges (PM10 455 is in the 430 to 510 band), did it notice that P3 has only 12 hours, did it follow the six headings every time.

## 7. Learning outcomes

- The persona, the constraints and the output format each do a different job. The format makes answers comparable and testable.
- Giving the model the exact breakpoint table is more reliable than asking it to "use the CPCB AQI".
- Writing instructions is iterative: each change should come from a failure observed in testing.
- A custom assistant is not an agent: it has no memory between chats, does not plan several steps, and cannot run code to check its own arithmetic.

## How to reproduce

1. In Gemini, open Gems (or Skills), choose **New**, and paste the name, description and the text from `instructions/v1.md`.
2. Open a new chat with the assistant and paste a prompt from `test_prompts.md`.
3. Run `python ground_truth.py` and compare.
