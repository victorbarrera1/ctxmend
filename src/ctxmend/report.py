"""Render reports as text, JSON, GitHub annotations or Markdown."""

from __future__ import annotations

import json
import os
import sys

from ctxmend.checks import Finding, Report


class Style:
    def __init__(self, enabled: bool):
        self.enabled = enabled

    def _wrap(self, code: str, text: str) -> str:
        return f"\033[{code}m{text}\033[0m" if self.enabled else text

    def bold(self, t: str) -> str:
        return self._wrap("1", t)

    def dim(self, t: str) -> str:
        return self._wrap("2", t)

    def red(self, t: str) -> str:
        return self._wrap("31", t)

    def yellow(self, t: str) -> str:
        return self._wrap("33", t)

    def green(self, t: str) -> str:
        return self._wrap("32", t)

    def cyan(self, t: str) -> str:
        return self._wrap("36", t)


def use_color(stream=None) -> bool:
    stream = stream or sys.stdout
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("FORCE_COLOR"):
        return True
    return hasattr(stream, "isatty") and stream.isatty()


def _plural(n: int, word: str) -> str:
    if n == 1:
        return f"{n} {word}"
    return f"{n} {word}es" if word.endswith(("x", "s", "ch", "sh")) else f"{n} {word}s"


def render_text(report: Report, style: Style) -> str:
    out: list[str] = []
    by_file: dict[str, list[Finding]] = {}
    for f in report.findings:
        by_file.setdefault(f.file, []).append(f)
    for path, items in by_file.items():
        out.append(style.bold(style.cyan(path)))
        for f in items:
            sev = style.red("error") if f.severity == "error" else style.yellow("warn ")
            pos = f"{f.line}:{f.col + 1}".ljust(7)
            tag = ""
            if f.fix:
                tag = style.green("  [fix]") if f.fix.confidence == "high" else style.yellow("  [guess]")
            out.append(f"  {style.dim(pos)} {sev}  {f.message}{tag}  {style.dim(f.code)}")
            if f.evidence:
                out.append(f"  {' ' * 7}        {style.dim(f.evidence)}")
        out.append("")
    scanned = _plural(len(report.files), "instruction file")
    if not report.findings:
        out.append(
            style.green(f"✓ No stale references in {scanned} ({_plural(report.refs_checked, 'reference')} checked).")
        )
    else:
        counts = ", ".join(
            _plural(n, word) for n, word in ((report.errors, "error"), (report.warnings, "warning")) if n
        )
        summary = f"✗ {_plural(len(report.findings), 'problem')} ({counts}) in {scanned}"
        out.append(style.red(summary) if report.errors else style.yellow(summary))
        high = sum(1 for f in report.findings if f.fix and f.fix.confidence == "high")
        guess = report.fixable - high
        if high:
            out.append(f"  {_plural(high, 'fix')} from git history: run {style.bold('ctxmend fix')}")
        if guess:
            out.append(
                f"  {_plural(guess, 'suggestion')} by closest match: run {style.bold('ctxmend fix --include-guesses')}"
            )
    if report.shallow:
        out.append(
            style.yellow(
                "! This is a shallow clone, so renames from older history are invisible. "
                "Fetch full history (fetch-depth: 0) for better fixes."
            )
        )
    return "\n".join(out).rstrip("\n")


def render_json(report: Report) -> str:
    data = {
        "root": report.root,
        "files": [{"path": a.path, "kind": a.kind} for a in report.files],
        "references_checked": report.refs_checked,
        "history_commits": report.history_commits,
        "shallow": report.shallow,
        "summary": {"errors": report.errors, "warnings": report.warnings, "fixable": report.fixable},
        "findings": [f.to_dict() for f in report.findings],
    }
    return json.dumps(data, indent=2)


def _escape_data(s: str) -> str:
    return s.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _escape_prop(s: str) -> str:
    return _escape_data(s).replace(":", "%3A").replace(",", "%2C")


def render_github(report: Report) -> str:
    out = []
    for f in report.findings:
        level = "error" if f.severity == "error" else "warning"
        msg = f.message
        if f.fix:
            msg += " (run `ctxmend fix" + (" --include-guesses" if f.fix.confidence != "high" else "") + "`)"
        if f.evidence:
            msg += f" [{f.evidence}]"
        title = _escape_prop("ctxmend " + f.code)
        props = f"file={_escape_prop(f.file)},line={f.line},col={f.col + 1},endColumn={f.end_col + 1},title={title}"
        out.append(f"::{level} {props}::{_escape_data(msg)}")
    return "\n".join(out)


def render_markdown(report: Report) -> str:
    if not report.findings:
        return f"### ctxmend\n\n✅ No stale references in {_plural(len(report.files), 'instruction file')}.\n"
    lines = [
        "### ctxmend",
        "",
        f"Found {_plural(len(report.findings), 'stale reference')} in your agent instruction files.",
        "",
        "| File | Line | Problem | Suggested fix |",
        "| --- | --- | --- | --- |",
    ]
    for f in report.findings:
        fix = ""
        if f.fix:
            fix = f"`{f.fix.old}` → `{f.fix.new}`" + ("" if f.fix.confidence == "high" else " (guess)")
        msg = f.message.replace("|", "\\|")
        lines.append(f"| `{f.file}` | {f.line} | {msg} | {fix} |")
    lines += ["", "Run `ctxmend fix` locally to apply the fixes that come from git history."]
    return "\n".join(lines) + "\n"
