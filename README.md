# ctxmend

**Your AGENTS.md says `src/api/`. You moved it to `src/server/` three weeks ago. ctxmend notices, and fixes it from your git history.**

Find and fix stale paths, scripts and globs in `AGENTS.md`, `CLAUDE.md`, Cursor rules, Copilot instructions and every other file your coding agent reads before it starts work.

[![ci](https://github.com/victorbarrera1/ctxmend/actions/workflows/ci.yml/badge.svg)](https://github.com/victorbarrera1/ctxmend/actions/workflows/ci.yml)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![python](https://img.shields.io/badge/python-3.11%2B-blue)
![dependencies](https://img.shields.io/badge/dependencies-0-brightgreen)

![ctxmend finding and fixing stale references in a repo](docs/demo.gif)

```bash
uvx --from git+https://github.com/victorbarrera1/ctxmend ctxmend
```

Run it at the root of any git repository. No config, no API keys, no network. Standard library only.

## Why

Instruction files rot. Code moves, scripts get renamed, docs get deleted, and nobody updates the file that tells the agent where things are. The agent then follows the old directions.

- A study of 356 repositories found stale code references in the documentation of **23%** of them, and argues the same drift hits AI configuration files ([Treude and Baltes, 2026](https://arxiv.org/abs/2606.09090)).
- In controlled runs, a stale test command in an instruction file cost the agent **about a third more tool calls**. Agents recovered from the failure, but **none of them repaired the instruction file** ([Mehtiyev et al., 2026](https://arxiv.org/abs/2611.09802)).

Linters that report broken paths already exist. ctxmend's difference is that it **reads your git history to know what each path became**, and rewrites it for you.

## What it checks

| Code | Problem | Fix |
|---|---|---|
| `CM001` | A path that was **moved or renamed** | Rewritten to the new path, from git history |
| `CM002` | A path that was **deleted** | Reported with the commit that deleted it |
| `CM003` | A path that does not exist and never did, inside a folder that does (to avoid false alarms on example paths) | Closest match, as a guess |
| `CM004` | An `npm`/`pnpm`/`yarn`/`bun` script, `make` target, `just` recipe or `task` that is not defined | Closest match, as a guess |
| `CM005` | A Cursor `globs:` or Copilot `applyTo:` pattern that **matches no files**, so the rule silently never loads | Rewritten when the folder was renamed |

It reads paths and commands from inline code, links, `@imports`, shell code blocks (following `cd`), and front matter.

**Files it understands:** `AGENTS.md`, `AGENT.md`, `CLAUDE.md`, `CLAUDE.local.md`, `.claude/rules/`, `GEMINI.md`, `.github/copilot-instructions.md`, `.github/instructions/*.instructions.md`, `.cursor/rules/*.mdc`, `.cursorrules`, `.windsurfrules`, `.windsurf/rules/`, `.clinerules`, `.roo/rules*/`, `.junie/guidelines.md`. Nested files in subfolders and monorepo packages are found too.

## Usage

```bash
ctxmend                       # check the repo in the current folder
ctxmend fix                   # apply fixes that come from git history
ctxmend fix --dry-run --diff  # preview them as a diff
ctxmend fix --include-guesses # also apply closest-match suggestions
ctxmend list                  # list instruction files and rough token counts
ctxmend check --format json   # text, json, github, markdown
```

`ctxmend check` exits with `1` when it finds errors (`--fail-on warning` or `--fail-on never` to change that).

`ctxmend fix` only touches the exact text it found, and only applies fixes backed by a commit unless you pass `--include-guesses`. Review the change with `git diff` like any other edit.

### Install

```bash
pipx install git+https://github.com/victorbarrera1/ctxmend   # or
uv tool install git+https://github.com/victorbarrera1/ctxmend
```

### GitHub Action

```yaml
# .github/workflows/agent-context.yml
name: agent context
on: [push, pull_request]
jobs:
  ctxmend:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0   # full history, so moves can be traced
      - uses: victorbarrera1/ctxmend@v0.1.0
        # with:
        #   args: --fail-on warning
```

Findings show up as annotations on the pull request diff and as a table in the job summary.

### pre-commit

```yaml
repos:
  - repo: https://github.com/victorbarrera1/ctxmend
    rev: v0.1.0
    hooks:
      - id: ctxmend
```

### Ignoring things

```markdown
<!-- ctxmend-ignore-next-line -->
The old layout used `legacy/` for everything.

Some path `build/out.js` <!-- ctxmend-ignore -->
<!-- ctxmend-ignore-file -->
```

Lines that say a path was removed, renamed or should not be used ("never", "don't", "deprecated", "formerly", "instead of" ...) are skipped automatically. You can also pass `--ignore CM003` or `--exclude 'examples/**'`.

## On real repositories

Checked against current clones of a dozen popular open-source repos with agent files (December 2026):

- **cline/cline**: 93 problems. 55 of them come from one commit that moved `src/` to `apps/vscode/src/`, and `ctxmend fix` rewrites all 55 from history.
- **continuedev/continue**: flagged `src/mcp.ts`, deleted in August 2025 and still referenced.
- **astral-sh/uv**, **openai/codex**, **langchain-ai/langgraph**, **modelcontextprotocol/python-sdk**, **browser-use**: clean, which is the point. A checker you run in CI has to stay quiet when nothing is wrong.

## How it works

1. Finds instruction files tracked by git.
2. Parses each into spans: inline code, links, shell blocks, front matter.
3. Pulls out paths, script names and globs, and resolves each relative to the file and its tool's config folder.
4. For anything missing, asks `git log` which commit removed it, then `git diff-tree -M` on that commit to see where it went. Renames are followed through chains (`a` to `b` to `c`), and a moved folder is followed even when the exact file was later split up.
5. Reads `package.json`, `Makefile`, `justfile` and `Taskfile.yml` near the file to check scripts.

History is read lazily, so large repos and `--filter=blob:none` clones take a second or two.

## Compared to

| | Reports stale refs | Fixes from git history | Cursor/Copilot globs | Zero deps |
|---|---|---|---|---|
| **ctxmend** | yes | yes | yes | yes |
| [agents-lint](https://www.npmjs.com/package/agents-lint) | yes | no | no | npm |
| [rulesync](https://github.com/dyoshikawa/rulesync) and other syncers | no | no | n/a | npm |

Syncers keep copies of one file in step across tools. ctxmend keeps what the file says in step with the code. They work well together.

## Contributing

Bug reports with a public repo where ctxmend is wrong are the most useful thing you can send. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE)
