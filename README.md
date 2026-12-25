# Agentic AI Lab Portfolio

Neer Dwivedi (24215217) · B.Sc. Data Science and AI, VI Semester · BDA403-6N Agentic AI

Every lab builds on one application: **AirWatch NCR**, an assistant that turns air quality readings from Delhi NCR monitoring stations into the National AQI (CPCB method), health advice and checked advisories. Each lab adds a layer.

| Work | Folder | What it adds |
|---|---|---|
| 1 | [`Lab01-Custom-Gemini-Assistant`](Lab01-Custom-Gemini-Assistant) | Custom Gemini assistant with a persona, the CPCB AQI table as instructions, and five test prompts checked against a reference script |
| 2 | [`Lab02-OpenAI-Chat-Completions`](Lab02-OpenAI-Chat-Completions) | Python chat assistant with the OpenAI SDK on Groq: secure keys, single and multi-turn chat, pinned facts plus a token-budget memory, error handling |
| 3 | [`Lab03-FastAPI-DataScience`](Lab03-FastAPI-DataScience) | FastAPI service with three custom actions (AQI, sensor data quality check, Mann-Kendall trend test) and an OpenAPI specification |
| 4 | [`Lab04-SemanticKernel-FunctionChains`](Lab04-SemanticKernel-FunctionChains) | Semantic Kernel plugins and a service wrapper running chains defined in JSON: load, screen, fill gaps, daily AQI, bulletin |
| LCA 2 | [`LCA-Activity-2-Groq-AI-Agent`](LCA-Activity-2-Groq-AI-Agent) | Air quality agent with function calling on Groq, plus a Semantic Kernel plugin and a semantic function that writes a notice for parents |
| 5 | [`Lab05-AutoGen-MultiAgent-GroupChat`](Lab05-AutoGen-MultiAgent-GroupChat) | AutoGen round-robin team (Analyst, HealthAdvisor, Writer, Reviewer) with tools, a shared evidence board, termination conditions and a consolidated answer |
| 7 | [`Lab7`](Lab7) | Behavior tree (py_trees) for a campus delivery robot: selector, sequences, blackboard, Retry / Inverter / OneShot decorators, three test scenarios. A different scenario from AirWatch NCR, set by the lab brief |
| 8 | [`Lab8`](Lab8) | CampusBot: Gemini function calling with 7 tools, a control-barrier layer (time, quota, clash, privacy, step), human confirmation and an action log; tested with and without barriers |
| 9 | [`Lab9`](Lab9) | RAG document assistant: LangChain, local embeddings and Chroma over the student handbook, exam rules and UGC regulations; cited answers, a 10-question evaluation and retrieval experiments |

**Data:** hourly PM2.5, PM10 and NO2 for five stations (Anand Vihar, ITO, Dwarka Sector 8, Sector 51 Gurugram, Sector 62 Noida), 1 to 14 November 2026, simulated with a fixed seed so that each station has a known behaviour to test against.

No API keys are stored in this repository. Keys are read from Colab Secrets or environment variables.
