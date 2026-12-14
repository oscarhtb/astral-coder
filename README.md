# astral-coder

Astral coder is a competitive programming helper. The central idea is helping the user to solve a high number of problems wasting less time, this is done by removing the need of writing code.

This tool is NOT meant to help the programmer develop implemetation skills, but to optimize the solving of a higher number of problems.

Basically, the default flow is:
1. The agent knows how to solve and implement the problem.
2. The programmer presents the solution at natural language.
3. The agent evaluates if the solution is correct and enough to solve the problem.

The programmer can also:
- Ask tips to solve the problem without receiving the problem solution.
- Give up and ask for the solution.

At evaluation, the agent can:
- Confirm that the presented solution is enough to solve the problem.
- Say that the solution is wrong and the reason why.
- Say that the solution is right, but is lacking information. And tell exactly at which part of the solution is the gap at.
- Ask for implementation details, if the code implementation of a part of the problem is not trivial, the agent will ask for the user at natural language how would the user approach the code writing.

## Graphical interface

Run the local practice room with Python 3.10 or newer from the repository root.

```sh
python -m pip install --target codeforces-scraper/vendor -r codeforces-scraper/requirements.txt
python gui_server.py --open
```

The server listens at [127.0.0.1:8765](http://127.0.0.1:8765/). Use `--port 8766` if that port is busy. The catalog and the bundled Watermelon exercise run with Python alone. The scraper packages enable live statements. If a statement fails to load, open it on Codeforces and use **Paste statement** in the practice room.

Search `questions.json` by problem name or ID, filter by rating, or shuffle the matching problems. You can also open a Codeforces contest, problemset, or gym link directly. The browser saves approach drafts and pasted statements locally. **Mark solved** records progress in `solved.txt` using the existing `4A - done` format.

The coach uses the evaluation rules in `AGENTS.md` for approach reviews, hints, and full solutions. Configure a provider in the same terminal before starting the server.

- For OpenAI, set `OPENAI_API_KEY`. Set `ASTRAL_OPENAI_MODEL` to use a different model from the default `gpt-5.4-mini`. The problem and approach are sent to the [OpenAI Responses API](https://platform.openai.com/docs/api-reference/responses/create) when you ask for feedback.
- For local coaching, start [Ollama](https://docs.ollama.com/api/chat) and set `ASTRAL_OLLAMA_MODEL` to the name of an installed chat model. This takes precedence if both providers are configured.
- Without a provider, choose a coaching action and use **Copy coach request** to paste the problem, approach, and instructions into your existing assistant.

## Codeforces scraper

Problem statements can be fetched from Codeforces as LaTeX-structured text for LLM use. See [`codeforces-scraper/README.md`](codeforces-scraper/README.md).

Quick start:

```bash
cd codeforces-scraper
bash install.sh
cf-problem "https://codeforces.com/problemset/problem/4/A"
```

## other features (to-do)
- Fetch solution, rating and tags directly from the provider.
- Create training contests based on rating level.
- Sync locally solved problems to a remote store.
