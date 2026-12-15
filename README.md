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

Run the following from the cloned repository with Python 3.10 or newer.

```sh
python -m pip install --user -e ".[codeforces,chatgpt]"
astral-coder activate
```

If `pip` reports that its script directory is outside your `PATH`, add that directory and open a new terminal. Omit `--user` if you are installing in an active virtual environment.

After installation, run `astral-coder activate` from any directory. It opens the practice room at [127.0.0.1:8765](http://127.0.0.1:8765/). Keep the terminal open while you use the app and press **Ctrl+C** to stop it. Use `astral-coder activate --port 8766` to choose a different port.

You can also run `python gui_server.py --open` from the repository root. The catalog and the bundled Watermelon exercise run with Python alone. For live statements when running without the install above, run `python -m pip install --target codeforces-scraper/vendor -r codeforces-scraper/requirements.txt`. If a statement fails to load, open it on Codeforces and use **Paste statement** in the practice room.

Search `questions.json` by problem name or ID, filter by rating, or shuffle the matching problems. You can also open a Codeforces contest, problemset, or gym link directly. The browser saves approach drafts and pasted statements locally. **Mark solved** records progress in `solved.txt` using the existing `4A - done` format.

Open **Model setup** in the Astral coach panel, choose a provider and model, and click **Connect model**. Enter a message in the coach panel and press **Enter** or click **Send**. The coach uses the evaluation rules in `AGENTS.md`, and conversations are saved per problem in the current browser.

- **Ollama** lists installed models while the [Ollama app](https://ollama.com/download) is running. For example, install a local chat model with `ollama pull qwen2.5-coder:1.5b`, then click **Refresh model list**.
- **ChatGPT plan** uses [OpenAI’s Sign in with ChatGPT flow](https://developers.openai.com/siwc/token-sharing-open-source) for eligible accounts. If you skipped the `chatgpt` extra above, install the verification dependency with `python -m pip install --target .vendor -r requirements-chatgpt.txt`, then restart the server. In **Model setup → ChatGPT**, select **Continue with ChatGPT** to review plan usage in your browser. If the tab is closed or blocked, click **Open ChatGPT sign-in** in the setup dialog. **Cancel sign-in** lets you start a new attempt. After approving plan usage, return to Astral Coder, choose a model, and click **Connect model**. Use **Manage usage** to review limits or **Sign out** to remove the local session.
- **OpenAI** reads the API key from `ASTRAL_CODER_API_KEY` by default. In **Model setup → OpenAI**, choose **Environment variable** and enter a different variable name if needed. If you set `ASTRAL_CODER_API_KEY_VAR` before launching the server, that name takes precedence at startup. Existing setups using `OPENAI_API_KEY` still work when the default variable is unset. You can also paste an [OpenAI API key](https://platform.openai.com/api-keys) into server memory for the current session. Sending a message uses the [OpenAI Responses API](https://platform.openai.com/docs/api-reference/responses/create).

For example, set the key in PowerShell 7.2 or later and launch the app from that terminal.

```powershell
$env:ASTRAL_CODER_API_KEY = Read-Host "OpenAI API key" -MaskInput
astral-coder activate
```

Restart the app from the shell that has the key whenever the environment variable changes. The app saves the provider, model, and variable name in the ignored `.astral-coach.json` file. A saved provider takes precedence over automatic provider selection, so if you already use Ollama, switch to OpenAI in **Model setup**. Set `ASTRAL_OPENAI_MODEL` or `ASTRAL_OLLAMA_MODEL` to choose a default model before a model is saved in the GUI.

ChatGPT sign-in credentials stay in the app’s local account store under `%LOCALAPPDATA%\AstralCoder` on Windows and the user’s XDG data directory on other systems.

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
