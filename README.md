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
- Track the questions that the user "solved". Since the user is not writing the code nor submiting to the remote judge, the tracking of problems will not be there, the agent could be able to store the information at a remote/local storage.