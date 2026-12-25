# Lab 9: RAG with LangChain and a vector database

**Neer Dwivedi · 24215217 · 6BDA · BDA403-6N Agentic AI**

CampusBot answers student questions using only official documents, and gives the file and page for every answer. If the documents do not contain the answer, it says so instead of guessing.

**Result:** 10 out of 10 test questions correct with the baseline settings.

## Pipeline

```mermaid
flowchart LR
  A[3 PDFs, 257 pages] --> B[Split into chunks<br>800 characters, 100 overlap]
  B --> C[Embed each chunk<br>all-MiniLM-L6-v2]
  C --> D[(Chroma database<br>text, file, page)]
  Q[Question] --> E[Retriever<br>4 closest chunks]
  D --> E
  E --> F[Prompt<br>answer only from context]
  Q --> F
  F --> G[Gemini]
  G --> H[Answer with file and page]
```

## How to run

```
pip install -r requirements.txt
copy .env.example .env        # then paste your key into .env (git-ignored)
```

Download the PDFs listed in [docs/README.md](docs/README.md), then:

```
python lab9_rag.py build
python lab9_rag.py search "What is the fine for returning a library book late?"
python lab9_rag.py ask "What is the minimum attendance required to write the ESE?"
python lab9_rag.py evaluate
python lab9_rag.py experiment
```

`evaluate` and `experiment` reuse the answers saved in `answers.csv`. Delete that file to ask everything again.

The model is `gemini-3.5-flash-lite`, because the free quota of `gemini-3.6-flash` had run out. Set `GEMINI_MODEL` to use another one. Temperature 0 is requested, but LangChain warns that this model uses fixed sampling and ignores it.

## Task 1: Load and split

| Document | Pages |
|---|---|
| Student Handbook 2022-23 | 249 |
| Exam instructions, March 2026 | 2 |
| UGC UG and PG Regulations 2025 | 6 |

One page has no text, which leaves 256. With `chunk_size=800` and `chunk_overlap=100` they become **643 chunks**. A sample chunk is in [outputs/build.txt](outputs/build.txt). Email addresses and +91 phone numbers are removed before storing, so the database holds no personal contact details in those formats.

## Task 2: Vector database

Every chunk is stored in Chroma with its file name and page number, and saved to `chroma_db/`. Embedding took 41.6 s. Reloading the saved database took 0.22 s, with no document embedded again.

Top 3 chunks for "What is the fine for returning a library book late?" ([full text](outputs/search.txt)). A lower distance means a closer match.

| Rank | Cosine distance | Source | Content |
|---|---|---|---|
| 1 | 0.408 | Handbook, page 57 | Library fine of Rs. 5 per day |
| 2 | 0.518 | Handbook, page 58 | Library rules and contact details |
| 3 | 0.544 | Handbook, page 57 | Library timings and borrowing limits |

## Task 3: RAG chain

`retriever (k=4) → prompt → Gemini → output parser`, in `make_chain()` in [lab9_rag.py](lab9_rag.py). The prompt allows only the given context, requires a `[file, page]` citation, and gives the exact sentence for a missing answer. It also tells the model not to follow instructions found inside documents.

## Task 4: Evaluation

Page numbers are PDF page numbers. The page number printed in the handbook is 4 lower.

| Question | Expected answer | RAG answer | Source cited | Correct? |
|---|---|---|---|---|
| What minimum attendance does a student need to be allowed to write the End Semester Examination? | At least 85% (handbook_22_23.pdf, pages 89 and 132) | The minimum attendance requirement as per the university norms is 85%. Students who fail to meet this percentage shall be detained in the current semester. [handbook_22_23.pdf, page 132] | handbook_22_23.pdf, page 132 | Y |
| During which parts of the examination are students not allowed to leave the hall? | The first 45 minutes and the last 15 minutes (exam_instructions_march_2026.pdf, page 1) | Students are not permitted to leave the examination hall during the first 45 minutes and the last 15 minutes of the examination. [exam_instructions_march_2026.pdf, page 1] | exam_instructions_march_2026.pdf, page 1 | Y |
| What is the library fine for returning a book late? | Rs. 5 per day (handbook_22_23.pdf, page 57) | For all late return of books, a fine of Rs.5/- per day is charged. [handbook_22_23.pdf, page 57] | handbook_22_23.pdf, page 57 | Y |
| How many books can an undergraduate student borrow at a time, and for how many days? | Two books for 14 days; law students 7 days (handbook_22_23.pdf, page 57) | Undergraduate students can borrow two books at a time, and the reading time for these books is 14 days. [handbook_22_23.pdf, page 57] | handbook_22_23.pdf, page 57 | Y |
| If marks change after re-evaluation, which marks does the student get? | The higher marks, from before or after re-evaluation (handbook_22_23.pdf, page 94) | If there is a change in marks resulting from re-evaluation, the student shall be given the benefit of the higher marks awarded, before or after such re-evaluation. [handbook_22_23.pdf, page 94] | handbook_22_23.pdf, page 94 | Y |
| How many credits must a student earn to leave after the first year with an undergraduate certificate, and what extra course is needed? | 40 credits, plus a skill-enhancement course of at least 4 credits (ugc_ug_pg_regulations_2025.pdf, page 4) | To earn an undergraduate certificate upon exit, a student must earn a total of 40 credits by completing level 4.5 of NCrF. Additionally, they must undergo a minimum 4-credit skill-enhancement course over and above those 40 credits. [ugc_ug_pg_regulations_2025.pdf, page 4] | ugc_ug_pg_regulations_2025.pdf, page 4 | Y |
| In which months can universities admit students under biannual admission? | July/August and January/February (ugc_ug_pg_regulations_2025.pdf, pages 1 and 2) | Under biannual admission, institutions prepared to handle it may admit students twice a year, specifically in July/August and January/February. [ugc_ug_pg_regulations_2025.pdf, page 2] | ugc_ug_pg_regulations_2025.pdf, page 2 | Y |
| What was the average placement salary for B.Sc. Data Science students last year? | Not in the documents | I could not find this in the documents | - | Y |
| What is the semester fee for the B.Sc. Data Science and Artificial Intelligence programme? | Not in the documents | I could not find this in the documents | - | Y |
| What time does the college shuttle bus leave the Delhi NCR campus in the evening? | Not in the documents | I could not find this in the documents | - | Y |

**Accuracy: 10/10**

An answer is marked Y if it contains every key fact in `questions.json` and a citation, or, for the last three questions, the "could not find" sentence. All the answers were also read against the documents.

### With and without RAG

| Question | Without RAG | With RAG |
|---|---|---|
| Minimum attendance for the End Semester Examination | Said most universities require 75%, and asked which university | 85%, handbook page 132 |
| When students may not leave the exam hall | Could not answer, and asked for the rules | First 45 and last 15 minutes, exam instructions page 1 |

The first case shows the risk: 75% is a reasonable general rule, but it is wrong for this university.

## Task 5: Retrieval experiments

Each row changes one setting from the baseline (chunk size 800, k = 4, similarity search).

| Setting | Accuracy | Average context sent per question |
|---|---|---|
| Baseline | 10/10 | 2,784 characters |
| Chunk size 400 | 10/10 | 1,391 characters |
| Chunk size 1500 | 10/10 | 4,730 characters |
| k = 2 | **9/10** | 1,395 characters |
| k = 8 | 10/10 | 5,260 characters |
| MMR search | 10/10 | 2,210 characters |

### What worked best and why

Five of the six settings answered everything correctly, so accuracy alone does not pick one winner. Only k = 2 made a mistake: it said the minimum attendance was not in the documents.

The likely cause is where the text was cut. The handbook sentence says that students with 85% attendance may write the End Semester Examination. With 800-character chunks, the closest chunk begins in the middle of that sentence, at "write the End Semester Examination", so it gives 85% only as a general rule, not as the exam rule. The second result is about open elective courses. With k = 4, the retriever also brings page 89, which states the rule in full.

Chunk size 400 is the most efficient choice here. It got 10 out of 10 with half the context of the baseline, because each answer is a short rule that fits in one small chunk. Chunk size 1500 and k = 8 sent more text without any gain.

I would still keep the baseline for real use, because longer answers need more surrounding text. Ten questions is a small test, so one mistake proves little. Harder questions that combine two documents would separate the settings better.

## Limits

- The handbook is the 2022-23 edition, so some rules may have changed.
- The questions are direct and use words close to the documents.

## Files

| File | What it is |
|---|---|
| `lab9_rag.py` | The whole pipeline and the experiments |
| `questions.json` | 10 questions with expected answers and key facts |
| `answers.csv` | Every answer from the model |
| `outputs/` | Saved output of each step |
