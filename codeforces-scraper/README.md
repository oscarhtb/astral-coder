# Codeforces Scraper

Fetch Codeforces problem statements and print them as **LaTeX-structured text** optimized for LLM consumption.

The official Codeforces API does not provide full problem statements. This tool scrapes the problem page HTML, normalizes math markup to standard LaTeX, and outputs labeled sections such as `[STATEMENT]`, `[INPUT]`, and `[SAMPLE_INPUT_1]`.

## Requirements

- Python 3.10+
- `pip`

## Installation

From this directory:

```bash
bash install.sh
```

This installs Python dependencies into `vendor/` and creates a symlink at `~/.local/bin/cf-problem`.

Make sure `~/.local/bin` is on your `PATH`:

```bash
export PATH="$HOME/.local/bin:$PATH"
```

## Usage

Fetch a problem by URL:

```bash
cf-problem "https://codeforces.com/problemset/problem/4/A"
```

Or run the script directly:

```bash
./cf-problem "https://codeforces.com/contest/1325/problem/A"
```

Validate a URL without downloading:

```bash
cf-problem --validate-only "https://codeforces.com/gym/102644/problem/A"
```

Save output to a file:

```bash
cf-problem "https://codeforces.com/problemset/problem/4/A" > problem.txt
```

## Supported URLs

- `https://codeforces.com/problemset/problem/{contestId}/{index}`
- `https://codeforces.com/contest/{contestId}/problem/{index}`
- `https://codeforces.com/gym/{gymId}/problem/{index}`

## Output format

```text
[TITLE]
A. Watermelon

[LIMITS]
time_limit: time limit per test 1 second
memory_limit: memory limit per test 64 megabytes

[STATEMENT]
... showed $w$ kilos ...

[INPUT]
The first line contains integer $w$ ($1 \le w \le 100$) ...

[OUTPUT]
Print $\texttt{YES}$ or $\texttt{NO}$ ...

[SAMPLE_INPUT_1]
8

[SAMPLE_OUTPUT_1]
YES

[NOTE]
...
```

Math handling:

- Codeforces `$$$x$$$` becomes `$x$`
- Display formulas become `$$...$$`
- Legacy `tex-span` HTML becomes inline LaTeX such as `$1 \le w \le 100$`

## Python API

```python
from cf_scraper import fetch_problem

problem = fetch_problem("https://codeforces.com/problemset/problem/4/A")
print(problem.title)
print(problem.statement)
print(problem.format())
```

## Project layout

```text
codeforces-scraper/
├── cf-problem      # CLI entry point
├── cf_scraper.py   # fetch + parse orchestration
├── cf_math.py      # HTML math -> LaTeX conversion
├── install.sh      # dependency installer
├── requirements.txt
└── vendor/         # local Python packages (created by install.sh)
```

## Troubleshooting

**`ModuleNotFoundError: No module named '_cffi_backend'`**

Run the installer again:

```bash
bash install.sh
```

**Cloudflare / empty response**

This scraper uses `curl_cffi` with Chrome impersonation to reduce Cloudflare blocks. If a request still fails, retry later or check your network.

**Reinstall dependencies**

```bash
rm -rf vendor
bash install.sh
```
