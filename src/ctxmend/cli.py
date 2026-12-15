"""Command line interface."""

from __future__ import annotations

import argparse
import os
import sys

from ctxmend import __version__
from ctxmend.checks import CODES, check
from ctxmend.discover import find_agent_files
from ctxmend.fix import apply, plan
from ctxmend.history import History
from ctxmend.repo import Repo
from ctxmend.report import Style, render_github, render_json, render_markdown, render_text, use_color

EPILOG = "Codes: " + ", ".join(f"{k} {v}" for k, v in CODES.items())


def _common(p: argparse.ArgumentParser) -> None:
    p.add_argument("path", nargs="?", default=".", help="repository to scan (default: current directory)")
    p.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="GLOB",
        help="skip instruction files matching GLOB (repeatable)",
    )
    p.add_argument(
        "--ignore", action="append", default=[], metavar="CODE", help="ignore a finding code such as CM005 (repeatable)"
    )
    p.add_argument(
        "--max-commits",
        type=int,
        default=5000,
        metavar="N",
        help="how much git history to read for renames (0 = all, default 5000)",
    )
    p.add_argument("--no-history", action="store_true", help="do not read git history")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ctxmend",
        description=(
            "Find and fix stale paths, scripts and globs in AGENTS.md, CLAUDE.md, Cursor, Copilot "
            "and other coding-agent instruction files."
        ),
        epilog=EPILOG,
    )
    parser.add_argument("--version", action="version", version=f"ctxmend {__version__}")
    sub = parser.add_subparsers(dest="command")

    p_check = sub.add_parser("check", help="report stale references (default)", epilog=EPILOG)
    _common(p_check)
    p_check.add_argument(
        "--format",
        choices=["text", "json", "github", "markdown"],
        default=None,
        help="output format (default: text, or github inside GitHub Actions)",
    )
    p_check.add_argument(
        "--fail-on",
        choices=["error", "warning", "never"],
        default="error",
        help="exit with 1 when findings of this level exist (default: error)",
    )

    p_fix = sub.add_parser("fix", help="rewrite stale references in place", epilog=EPILOG)
    _common(p_fix)
    p_fix.add_argument(
        "--include-guesses",
        action="store_true",
        help="also apply closest-match suggestions, not only fixes from git history",
    )
    p_fix.add_argument("--dry-run", action="store_true", help="show what would change without writing files")
    p_fix.add_argument("--diff", action="store_true", help="print a unified diff instead of one line per change")

    p_list = sub.add_parser("list", help="list the instruction files ctxmend finds, with rough token counts")
    p_list.add_argument("path", nargs="?", default=".")
    p_list.add_argument("--exclude", action="append", default=[], metavar="GLOB")
    return parser


def _scan(args):
    if not os.path.isdir(args.path):
        raise SystemExit(f"ctxmend: not a directory: {args.path}")
    repo = Repo(args.path)
    agents = find_agent_files(repo.files, tuple(args.exclude))
    history = History() if args.no_history else History.load(repo, args.max_commits)
    report = check(repo, agents, history, tuple(code.upper() for code in args.ignore))
    return repo, report


def cmd_check(args) -> int:
    _repo, report = _scan(args)
    fmt = args.format or ("github" if os.environ.get("GITHUB_ACTIONS") == "true" else "text")
    if fmt == "json":
        print(render_json(report))
    elif fmt == "github":
        text = render_github(report)
        if text:
            print(text)
        print(
            render_text(report, Style(False)).splitlines()[-1]
            if report.findings
            else f"ctxmend: no stale references in {len(report.files)} instruction files"
        )
        summary = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary:
            with open(summary, "a", encoding="utf-8") as fh:
                fh.write(render_markdown(report))
    elif fmt == "markdown":
        print(render_markdown(report), end="")
    else:
        if not report.files:
            print(
                "No agent instruction files found "
                "(AGENTS.md, CLAUDE.md, .cursor/rules, .github/copilot-instructions.md, ...)."
            )
            return 0
        print(render_text(report, Style(use_color())))
    if args.fail_on == "never":
        return 0
    if args.fail_on == "warning" and report.findings:
        return 1
    return 1 if report.errors else 0


def cmd_fix(args) -> int:
    repo, report = _scan(args)
    todo = plan(report.findings, args.include_guesses)
    style = Style(use_color())
    if not todo:
        print(
            style.green("Nothing to fix.")
            if not report.findings
            else "No automatic fixes available. Run `ctxmend check` to see what needs a human."
        )
        return 0
    diffs, applied = apply(repo.root, todo, write=not args.dry_run)
    if args.diff:
        for diff in diffs.values():
            for line in diff.splitlines():
                if line.startswith("+") and not line.startswith("+++"):
                    print(style.green(line))
                elif line.startswith("-") and not line.startswith("---"):
                    print(style.red(line))
                else:
                    print(line)
    else:
        for f in applied:
            where = style.dim(f"{f.file}:{f.line}")
            print(f"{where}  {style.red(f.fix.old)} → {style.green(f.fix.new)}")
    verb = "Would fix" if args.dry_run else "Fixed"
    refs = f"{len(applied)} reference{'s' if len(applied) != 1 else ''}"
    files = f"{len(diffs)} file{'s' if len(diffs) != 1 else ''}"
    print(style.bold(f"{verb} {refs} in {files}."))
    left = len(report.findings) - len(applied)
    if left:
        print(f"{left} left for a human: run `ctxmend check`.")
    return 0


def cmd_list(args) -> int:
    repo = Repo(args.path)
    agents = find_agent_files(repo.files, tuple(args.exclude))
    if not agents:
        print("No agent instruction files found.")
        return 0
    rows = []
    total = 0
    for a in agents:
        text = repo.read(a.path)
        tokens = max(1, round(len(text) / 4)) if text else 0
        total += tokens
        rows.append((a.path, a.kind, str(text.count("\n") + 1), f"~{tokens:,}"))
    widths = [max(len(r[i]) for r in rows + [("file", "kind", "lines", "tokens")]) for i in range(4)]
    header = ("file", "kind", "lines", "tokens")
    print("  ".join(h.ljust(w) for h, w in zip(header, widths, strict=True)))
    for r in rows:
        print("  ".join(c.ljust(w) if i < 2 else c.rjust(w) for i, (c, w) in enumerate(zip(r, widths, strict=True))))
    print(f"\n{len(agents)} files, ~{total:,} tokens (about 4 characters per token)")
    return 0


def _utf8_output() -> None:
    """Windows pipes default to a legacy code page that cannot print ✓, ✗ or →."""
    for stream in (sys.stdout, sys.stderr):
        encoding = (getattr(stream, "encoding", "") or "").lower().replace("-", "")
        if encoding != "utf8" and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    _utf8_output()
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser()
    if not argv or argv[0] not in {"check", "fix", "list", "-h", "--help", "--version"}:
        argv = ["check", *argv]
    args = parser.parse_args(argv)
    if args.command == "fix":
        return cmd_fix(args)
    if args.command == "list":
        return cmd_list(args)
    return cmd_check(args)
