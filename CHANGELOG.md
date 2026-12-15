# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0] - 2026-12-15

### Added

- `ctxmend check`: finds moved (`CM001`), deleted (`CM002`) and missing (`CM003`) paths, undefined scripts and targets (`CM004`) and Cursor/Copilot globs that match nothing (`CM005`).
- Fixes for moved paths and renamed glob folders, read from git history (renames are followed through chains).
- `ctxmend fix` with `--dry-run`, `--diff` and `--include-guesses`.
- `ctxmend list` with rough token counts per instruction file.
- Output as text, JSON, GitHub annotations and a Markdown job summary.
- Support for AGENTS.md, CLAUDE.md, GEMINI.md, Copilot, Cursor, Windsurf, Cline, Roo and Junie files.
- Script checks for npm, pnpm, yarn, bun, make, just and Task.
- Ignore comments: `ctxmend-ignore`, `ctxmend-ignore-next-line`, `ctxmend-ignore-file`.
- GitHub Action and pre-commit hook.

[Unreleased]: https://github.com/victorbarrera1/ctxmend/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/victorbarrera1/ctxmend/releases/tag/v0.1.0
