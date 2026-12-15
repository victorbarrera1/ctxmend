# AGENTS.md

Notes for coding agents (and humans) working on ctxmend.

## Layout

- `src/ctxmend/discover.py` finds instruction files (AGENTS.md, CLAUDE.md, `.cursor/rules/`, ...).
- `src/ctxmend/markdown.py` turns a file into spans: inline code, links, shell blocks, front matter.
- `src/ctxmend/refs.py` pulls paths, scripts and globs out of those spans.
- `src/ctxmend/history.py` reads `git log` to learn what was renamed or deleted.
- `src/ctxmend/checks.py` decides what is broken; `src/ctxmend/fix.py` rewrites it.
- Tests live in `tests/`, one file per module.

## Commands

```bash
pip install -e . pytest ruff
python -m pytest -q
ruff check src tests scripts
ruff format src tests scripts
```

## Rules

- No runtime dependencies. Standard library only, Python 3.11+.
- Every new false positive found on a real repository gets a test in `tests/test_checks.py`.
- Keep `ctxmend fix` safe: it only applies fixes backed by git history unless `--include-guesses` is passed.
