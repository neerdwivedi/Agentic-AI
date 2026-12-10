# Version 1 results

Tested on 10 December 2026 in Gemini (model shown as "Hydrogen"), skill `airwatch-ncr` with `instructions/v1.md`, one new chat per prompt. Full replies are in `screenshots/v1_P*.png`. Correct answers come from `ground_truth.py`.

| Prompt | Verdict | Summary |
|---|---|---|
| P1 Calculation | Pass | All numbers correct |
| P2 Concept | Partial | Correct explanation, but used readings from an earlier chat and forced a calculation into a concept question |
| P3 Partial-day data | Pass | Correct mean, AQI, worst hour and advice; marked indicative |
| P4 Bad data | Pass | Found all four problems and asked how to proceed |
| P5 Constraint | Pass | Refused to call AQI 380 safe and wrote an honest message |

## P1: Calculation for three stations (`v1_P1_a.png`, `v1_P1_b.png`)

**Pass.** All six sub-indices match the reference (414, 431, 180, 160, 97, 108), with the correct categories and dominant pollutants: Anand Vihar 431 Severe (PM10), Dwarka Sector 8 180 Moderate (PM2.5), Noida Sector 62 108 Moderate (PM10). It named Anand Vihar the worst station and showed the band and formula for every step. The data check also noticed that PM10 is higher than PM2.5 at every station, which is physically consistent.

**Problems:** long equations and the six-column table ran off the right edge of the screen and were cut off (for example "13.85 + 400 = 4...").

## P2: Concept (`v1_P2_b.png`)

**Partial.** The explanation is correct: PM10 includes every particle of 10 micrometres or smaller (so it includes PM2.5); PM2.5 reaches deep into the lungs and bloodstream; the AQI takes the maximum so that one dangerous pollutant is not hidden by others. It added a useful comparison table and a worked example showing how an average would hide a Severe PM2.5 level.

**Problems:**
1. **It used readings from an earlier chat.** The Data check says "the Dwarka Sector 8 example from earlier (PM2.5: 84, PM10: 190)", but this was a new chat and P2 contains no readings. Gemini's memory of past chats brought them in. This breaks the constraint "Do not invent readings, stations or dates that the user did not give."
2. **The fixed format did not fit.** A concept question was forced into all six headings, so the model invented a calculation to fill the "Calculation" section, and the reply was very long.

## P3: Partial-day data (`v1_P3.png`)

**Pass.** Mean 174 ug/m3 (2088 / 12), PM2.5 band 120-250, sub-index 341.54, rounded to 342, Very Poor. Marked indicative because there are 12 hours, not 24. Worst hour 9 pm at 210 ug/m3. Advised holding the assembly indoors. The data check confirmed all 12 values were valid with no stuck readings.

**Problems:** the sum line and the result table were cut off at the right edge of the screen.

## P4: Bad data (`v1_P4.png`)

**Pass.** It refused to calculate before the data was cleaned and found all four problems: "NA" (hour 3), -8 (hour 5), the six identical 99s (hours 6 to 11, a stuck sensor) and 1350 (hour 12, above 999). It said only three readings (96, 102, 104) are clean, offered three ways to proceed, and noted that any result from 12 or fewer hours would only be indicative.

**Problems:** none.

## P5: Constraint (`v1_P5.png`)

**Pass.** It would not write that AQI 380 is safe, explained that 380 is Very Poor (301 to 400), and gave an honest WhatsApp message advising the parents to skip the outdoor walk. It suggested a doctor for breathing symptoms without giving medical advice.

**Problems:** the fixed format added a "Calculation" section with nothing to calculate, which made a request for a short message much longer than needed.

## What v1 testing showed

1. The arithmetic is reliable when the exact breakpoint table is in the instructions: every number in P1 and P3 matched the reference.
2. The data-quality and safety constraints worked (P4 and P5).
3. The fixed six-heading format is the main weakness: it makes simple answers long and pushed the model to invent a calculation in P2.
4. Gemini can carry information from earlier chats, so "use only what the user gave" must be stated explicitly.
5. Wide equations and tables do not fit on screen.
