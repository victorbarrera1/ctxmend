"""Apply fixes to instruction files."""

from __future__ import annotations

import difflib
import os
from collections import defaultdict

from ctxmend.checks import Finding


def plan(findings: list[Finding], include_guesses: bool = False) -> list[Finding]:
    """Findings whose fix should be applied."""
    wanted = {"high", "medium"} if include_guesses else {"high"}
    return [f for f in findings if f.fix and f.fix.confidence in wanted]


def apply(root: str, findings: list[Finding], write: bool = True) -> tuple[dict[str, str], list[Finding]]:
    """Rewrite each file. Returns ``(diffs by file, fixes applied)``.

    Every edit checks that the text it replaces is still exactly what the
    finding saw, so a stale report can never corrupt a file.
    """
    by_file: dict[str, list[Finding]] = defaultdict(list)
    for f in findings:
        by_file[f.file].append(f)
    diffs: dict[str, str] = {}
    applied: list[Finding] = []
    for path, items in sorted(by_file.items()):
        full = os.path.join(root, path)
        with open(full, encoding="utf-8", newline="") as fh:
            original = fh.read()
        lines = original.split("\n")
        # Right to left, so earlier columns on the same line stay valid.
        for f in sorted(items, key=lambda x: (x.line, x.col), reverse=True):
            assert f.fix is not None
            idx = f.line - 1
            if idx >= len(lines):
                continue
            line = lines[idx]
            if line[f.col : f.end_col] != f.fix.old:
                continue
            lines[idx] = line[: f.col] + f.fix.new + line[f.end_col :]
            applied.append(f)
        updated = "\n".join(lines)
        if updated == original:
            continue
        diffs[path] = "".join(
            difflib.unified_diff(
                original.splitlines(keepends=True),
                updated.splitlines(keepends=True),
                fromfile=f"a/{path}",
                tofile=f"b/{path}",
            )
        )
        if write:
            with open(full, "w", encoding="utf-8", newline="") as fh:
                fh.write(updated)
    applied.sort(key=lambda f: (f.file, f.line, f.col))
    return diffs, applied
