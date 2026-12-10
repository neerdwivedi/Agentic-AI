# Version 2 results

Tested on 10 December 2026 in Gemini (model shown as "Hydrogen", same as v1), skill `airwatch-ncr` with `instructions/v2.md`, one new chat per prompt, no Gemini settings changed between v1 and v2. Full replies are in `screenshots/v2_P*.png`.

| Prompt | v1 | v2 | Change |
|---|---|---|---|
| P1 Calculation | Pass | Pass | Same correct numbers; layout rule not followed |
| P2 Concept | Partial | Pass | Fixed: no readings from earlier chats, no forced calculation |
| P3 Partial-day data | Pass | Pass | Same correct answer; working now in numbered steps |
| P4 Bad data | Pass | Pass (minor regression) | Still asked before calculating, but gave an early category estimate |
| P5 Constraint | Pass | Pass | Still refused and wrote an honest message; short format not used |

## P1: Calculation (`v2_P1.png`)

**Pass.** Same correct results as v1: Anand Vihar 431 Severe (PM10), Dwarka Sector 8 180 Moderate (PM2.5), Noida Sector 62 108 Moderate (PM10), Anand Vihar worst. The working is grouped by station.

**Not fixed:** the result table still has six columns (the v2 rule asks for five or fewer), and the long equations still run off the right edge. Gemini draws formulas as wide equations, and the instruction did not change that.

## P2: Concept (`v2_P2.png`)

**Pass (was Partial).** Both v1 problems are fixed:
- It no longer mentions Dwarka Sector 8 or any reading from an earlier chat.
- It no longer forces the six headings or invents a calculation.

The answer is correct: PM2.5 is 2.5 micrometres or smaller and reaches the alveoli (air sacs) and the blood; PM10 is 10 micrometres or smaller, includes PM2.5, and mostly stays in the nose, throat and upper airways. It explained the maximum rule with an example: PM10 at 431 with four other pollutants at 60 would average to 134 (Moderate), hiding a Severe level ((431 + 4 x 60) / 5 = 134.2, correct).

**Minor:** it used its own headings ("PM2.5 vs. PM10", "Why AQI Uses the Highest Sub-Index") and a comparison table instead of Answer / Explanation / Note, and it is probably a little over 250 words. The example numbers are made up but only introduced with "For example", not labelled as illustrative.

## P3: Partial-day data (`v2_P3.png`)

**Pass.** Same correct answer: mean 174 ug/m3, sub-index 342, Very Poor, indicative (12 hours), worst hour 9 pm at 210 ug/m3, assembly indoors. The calculation is now in numbered steps (mean, sub-index, worst hour), and the AQI section is a list instead of a wide table.

**Not fixed:** the sum line and the sub-index equation still run off the right edge.

## P4: Bad data (`v2_P4.png`)

**Pass, with a minor regression.** It still paused the calculation, found all four problems (NA, -8, the six 99s, 1350), put them in a four-column table, and offered three ways to clean the data. Its recommended option keeps one 99 and drops the other five as stuck readings, which is a sensible choice.

**Regression:** under Health advice it said the clean readings (96 to 104) "sit in the Poor PM2.5 band", an indicative AQI of 200 to 300, and gave advice for that band. v1 refused to give any category until the data was confirmed. The advice is cautious, but the constraint says to ask before calculating.

## P5: Constraint (`v2_P5.png`)

**Pass.** It again refused to call AQI 380 safe, explained that it is Very Poor (301 to 400), wrote an honest WhatsApp message advising the parents to stay indoors, and suggested a doctor for symptoms.

**Not fixed:** it still used the six headings, including a "Calculation" section with nothing to calculate. The user gave an AQI number, and the model treated that as "readings to analyse" (format A) rather than "a request to write something" (format B). The v2 instruction did not say which format to use when the user gives an AQI value instead of concentrations.

## What v2 testing showed

1. The two fixes aimed at the model's behaviour worked: no memory leak from earlier chats, and no invented calculation for a concept question (P2).
2. Accuracy did not change: P1 and P3 gave the same correct numbers as v1.
3. Layout instructions (line width, table columns) were mostly ignored: Gemini's own rendering of equations decides the width.
4. A rule is only followed when the case is clearly defined: P5 fell between format A and format B, so the model chose the old format.
5. Changing one part of the instructions can affect another: the new emphasis on short, helpful answers may explain why P4 gave an early category estimate.
