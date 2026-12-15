# Contributing to ctxmend

Thanks for helping. The most useful contribution is a **public repository where ctxmend gets it wrong**: a false alarm, a missed stale path or a bad fix. Open an issue with the repo, the commit you checked and the output.

## Set up

```bash
git clone https://github.com/victorbarrera1/ctxmend
cd ctxmend
python -m venv .venv && . .venv/bin/activate
pip install -e . pytest ruff
python -m pytest -q
```

## Branches

The project uses git flow:

- `main` holds released versions only, each with a tag (`v0.1.0`).
- `develop` is where work comes together.
- Start new work on `feature/<short-name>` from `develop`, and open the pull request against `develop`.
- Bug fixes for a release go on `fix/<short-name>`.
- Releases are cut on `release/<version>`, merged into `main` and tagged, then merged back into `develop`.

Merges use `git merge --no-ff` so each feature stays visible in the history.

## Commits

Small commits, one topic each, in the form `type(scope): description`, for example `fix(refs): ignore version numbers that look like paths`. Types: `feat`, `fix`, `docs`, `test`, `refactor`, `chore`. Keep each commit green: tests and `ruff check` pass.

## Rules for the code

- No runtime dependencies. Standard library only, Python 3.11+.
- A false positive is worse than a missed problem: people turn off noisy CI checks. Every false positive you fix gets a test.
- `ctxmend fix` must never write something it cannot back up. Fixes from git history are `high` confidence; anything guessed stays behind `--include-guesses`.

## Before you open a pull request

```bash
ruff format src tests scripts
ruff check src tests scripts
python -m pytest -q
```

If you change the CLI output, regenerate the demo with `pip install pillow && python scripts/demo_gif.py`.
