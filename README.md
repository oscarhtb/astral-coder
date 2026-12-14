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

Open **Model setup** in the Astral coach panel, choose a provider and model, and click **Connect model**. Enter a message in the coach panel and press **Enter** or click **Send**. The coach uses the evaluation rules in `AGENTS.md`, and conversations are saved per problem in the current browser.

- **Ollama** lists installed models while the [Ollama app](https://ollama.com/download) is running. For example, install a local chat model with `ollama pull qwen2.5-coder:1.5b`, then click **Refresh model list**.
- **OpenAI** accepts a model ID and an [OpenAI API key](https://platform.openai.com/api-keys) in the setup dialog. Sending a message uses the [OpenAI Responses API](https://platform.openai.com/docs/api-reference/responses/create). An API key entered in the app stays in server memory until restart.

The app saves the provider and model in the ignored `.astral-coach.json` file. For terminal setup, `OPENAI_API_KEY` supplies a key across restarts, and `ASTRAL_OPENAI_MODEL` or `ASTRAL_OLLAMA_MODEL` can set a default before a model is saved in the GUI.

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
