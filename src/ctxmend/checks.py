"""Check references against the repository and its history."""

from __future__ import annotations

import difflib
import posixpath
import re
from dataclasses import dataclass, field

from ctxmend.discover import AgentFile, glob_match
from ctxmend.history import History
from ctxmend.manifests import all_package_names, other_definitions, tasks_for
from ctxmend.markdown import parse
from ctxmend.refs import KNOWN_NAMES, GlobRef, PathRef, TaskRef, extract_refs
from ctxmend.repo import Repo

CODES = {
    "CM001": "path was moved",
    "CM002": "path was deleted",
    "CM003": "path does not exist",
    "CM004": "task or script does not exist",
    "CM005": "glob matches no files",
}

# A line that talks about a path in the past, or forbids it, mentions it on purpose:
# "Never recreate `src/api`", "`lib/` was renamed to `src/`".
INTENTIONAL = re.compile(
    r"\b(never|don'?t|do not|must not|should not|shouldn'?t|avoid|no longer|removed|deleted|"
    r"deprecated|legacy|formerly|previously|used to|renamed|moved from|instead of|replaced?|"
    r"migrated from|obsolete)\b",
    re.IGNORECASE,
)

RUNNER_LABEL = {
    "npm": "npm script",
    "pnpm": "pnpm script",
    "yarn": "yarn script",
    "bun": "bun script",
    "make": "make target",
    "just": "just recipe",
    "task": "Taskfile task",
}


@dataclass
class Fix:
    old: str
    new: str  # empty string never used: deletions are left to people
    confidence: str  # "high" (from git history) | "medium" (closest match)


@dataclass
class Finding:
    file: str
    line: int
    col: int  # 0-based
    end_col: int
    code: str
    severity: str  # "error" | "warning"
    message: str
    fix: Fix | None = None
    evidence: str = ""

    def to_dict(self) -> dict:
        d = {
            "file": self.file,
            "line": self.line,
            "column": self.col + 1,
            "end_column": self.end_col + 1,
            "code": self.code,
            "severity": self.severity,
            "message": self.message,
            "evidence": self.evidence,
            "fix": None,
        }
        if self.fix:
            d["fix"] = {"old": self.fix.old, "new": self.fix.new, "confidence": self.fix.confidence}
        return d


@dataclass
class Report:
    root: str
    files: list[AgentFile]
    findings: list[Finding] = field(default_factory=list)
    refs_checked: int = 0
    history_commits: int = 0
    shallow: bool = False

    @property
    def errors(self) -> int:
        return sum(f.severity == "error" for f in self.findings)

    @property
    def warnings(self) -> int:
        return sum(f.severity == "warning" for f in self.findings)

    @property
    def fixable(self) -> int:
        return sum(f.fix is not None for f in self.findings)


def check(
    repo: Repo,
    agent_files: list[AgentFile],
    history: History,
    ignore: tuple[str, ...] = (),
) -> Report:
    report = Report(repo.root, agent_files, shallow=repo.is_shallow)
    pending: list[tuple[AgentFile, PathRef, list[tuple[str, str]]]] = []
    for agent in agent_files:
        doc = parse(agent.path, repo.read(agent.path))
        if doc.ignore_all:
            continue
        intentional = {i + 1 for i, line in enumerate(doc.lines) if INTENTIONAL.search(line)}
        seen: set[tuple[int, int]] = set()
        for ref in extract_refs(doc, agent):
            key = (ref.line, ref.start)
            if key in seen:
                continue
            seen.add(key)
            report.refs_checked += 1
            if isinstance(ref, PathRef):
                if ref.line in intentional:
                    continue
                cands = _candidates(ref)
                if cands is None or any(repo.exists(c) for c, _ in cands):
                    continue
                pending.append((agent, ref, cands))
            elif isinstance(ref, TaskRef):
                finding = _check_task(repo, agent, ref)
                if finding:
                    report.findings.append(finding)
            elif isinstance(ref, GlobRef):
                finding = _check_glob(repo, history, agent, ref)
                if finding:
                    report.findings.append(finding)

    # Paths that git ignores (build output, local env files) are legitimate to mention.
    all_cands = sorted({c for _, _, cands in pending for c, _ in cands})
    ignored = repo.ignored(all_cands)
    for agent, ref, cands in pending:
        if any(c in ignored or c.rstrip("/") in ignored for c, _ in cands):
            continue
        finding = _check_path(repo, history, agent, ref, cands)
        if finding:
            report.findings.append(finding)

    report.history_commits = history.commits_read
    report.findings = [f for f in report.findings if f.code not in ignore]
    report.findings.sort(key=lambda f: (f.file, f.line, f.col))
    return report


def _candidates(ref: PathRef) -> list[tuple[str, str]] | None:
    """Possible repo paths for a reference, each with the base it was resolved from."""
    core = ref.core[2:] if ref.core.startswith("./") else ref.core
    out: dict[str, str] = {}
    for base in ref.bases:
        joined = posixpath.normpath(posixpath.join(base, core)) if base else posixpath.normpath(core)
        if joined.startswith("../") or joined == "..":
            continue
        if joined == ".":
            return None
        out.setdefault(joined, base)
    return list(out.items()) or None


def _relative(target: str, base: str) -> str:
    if not base:
        return target
    return posixpath.relpath(target, base)


def _check_path(
    repo: Repo, history: History, agent: AgentFile, ref: PathRef, cands: list[tuple[str, str]]
) -> Finding | None:
    shown = ref.core
    end = ref.start + len(ref.core)
    for cand, base in cands:
        moved = history.follow(cand, repo)
        if moved:
            new_path, event = moved
            new_text = _relative(new_path, base)
            if ref.core.startswith("./") and not new_text.startswith("../"):
                new_text = "./" + new_text
            if ref.trailing_slash:
                new_text = new_text.rstrip("/") + "/"
            return Finding(
                agent.path,
                ref.line,
                ref.start,
                end,
                "CM001",
                "error",
                f"`{shown}` was moved to `{new_text}`",
                Fix(ref.core, new_text, "high"),
                f"renamed in {event.commit} on {event.date}",
            )
    bare = "/" not in ref.core.strip("./").rstrip("/")
    if bare and any(posixpath.basename(f) == posixpath.basename(ref.core.rstrip("/")) for f in repo.files):
        return None  # A generic file name like `pyproject.toml` that exists elsewhere.
    for cand, _ in cands:
        event = history.deletion(cand)
        if event:
            return Finding(
                agent.path,
                ref.line,
                ref.start,
                end,
                "CM002",
                "error",
                f"`{shown}` was deleted",
                None,
                f"deleted in {event.commit} on {event.date}",
            )
    existed = [(c, b) for c, b in cands if history.existed(c)]
    if existed:
        first, base = existed[0]
        evidence = "existed earlier in git history"
    else:
        # No history to go on. Only flag paths whose parent directory exists,
        # that are not a shorthand for a deeper path, and that do not look
        # like a MIME type, a git ref or a GitHub Action.
        last = posixpath.basename(ref.core.rstrip("/"))
        no_ext = not ref.trailing_slash and "." not in last[1:] and last not in KNOWN_NAMES
        if bare or no_ext or ref.core.startswith(NOT_PATHS) or _is_suffix_of_existing(repo, ref.core):
            return None
        anchored = [(c, b) for c, b in cands if "/" in c.rstrip("/") and repo.exists(posixpath.dirname(c.rstrip("/")))]
        if not anchored:
            return None
        first, base = anchored[0]
        evidence = f"`{posixpath.dirname(first.rstrip('/'))}/` exists but this entry does not"
    guess = _closest_file(repo, ref.core, first)
    fix = None
    message = f"`{shown}` does not exist"
    if guess:
        new_text = _relative(guess, base)
        if ref.trailing_slash:
            new_text = new_text.rstrip("/") + "/"
        fix = Fix(ref.core, new_text, "medium")
        message += f"; did you mean `{new_text}`?"
    severity = "error" if existed else "warning"
    return Finding(agent.path, ref.line, ref.start, end, "CM003", severity, message, fix, evidence)


NOT_PATHS = (
    "application/",
    "text/",
    "image/",
    "audio/",
    "video/",
    "multipart/",
    "font/",
    "refs/",
    "origin/",
    "upstream/",
    "actions/",
    "github/",
)


def _is_suffix_of_existing(repo: Repo, core: str) -> bool:
    tail = "/" + core.lstrip("./").rstrip("/")
    return any(p.endswith(tail) for p in repo.files) or any(d.endswith(tail) for d in repo.dirs)


def _closest_file(repo: Repo, core: str, cand: str) -> str | None:
    name = posixpath.basename(core.rstrip("/"))
    if core.endswith("/"):
        matches = [d for d in repo.dirs if posixpath.basename(d) == name]
    else:
        matches = [f for f in repo.files if posixpath.basename(f) == name]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        best = difflib.get_close_matches(cand, matches, n=2, cutoff=0.6)
        if len(best) == 1:
            return best[0]
    return None


TS_BINS = {
    "tsc",
    "tsx",
    "vitest",
    "jest",
    "eslint",
    "prettier",
    "next",
    "vite",
    "turbo",
    "biome",
    "playwright",
    "changeset",
    "tsup",
    "tsdown",
    "nx",
    "lerna",
}


def _check_task(repo: Repo, agent: AgentFile, ref: TaskRef) -> Finding | None:
    tasks = tasks_for(repo, ref.runner, ref.cwd, ref.makefile)
    label = RUNNER_LABEL[ref.runner]
    if tasks is None or ref.name in tasks.names or not tasks.complete:
        return None
    if ref.runner in {"pnpm", "yarn"} and (ref.name in TS_BINS or ref.name in all_package_names(repo)):
        return None  # ``pnpm tsx`` runs a package binary, not a script.
    end = ref.start + len(ref.name)
    elsewhere = other_definitions(repo, ref.runner, ref.name, tasks.manifest)
    if elsewhere:
        where = f"`{elsewhere[0]}`" + (f" and {len(elsewhere) - 1} more" if len(elsewhere) > 1 else "")
        return Finding(
            agent.path,
            ref.line,
            ref.start,
            end,
            "CM004",
            "warning",
            f"{label} `{ref.name}` is not in {tasks.manifest} where this runs; it is defined in {where}",
            None,
            "run it from that directory, or say so in the instructions",
        )
    close = difflib.get_close_matches(ref.name, sorted(tasks.names), n=1, cutoff=0.7)
    message = f"{label} `{ref.name}` is not defined in {tasks.manifest}"
    fix = None
    if close:
        message += f"; did you mean `{close[0]}`?"
        fix = Fix(ref.name, close[0], "medium")
    return Finding(agent.path, ref.line, ref.start, end, "CM004", "error", message, fix, f"read {tasks.manifest}")


def _check_glob(repo: Repo, history: History, agent: AgentFile, ref: GlobRef) -> Finding | None:
    pattern = ref.pattern
    if pattern.startswith("!") or pattern in {"*", "**", "**/*"}:
        return None
    full = posixpath.join(ref.base, pattern) if ref.base and not pattern.startswith("**") else pattern
    if any(glob_match(full, f) or glob_match(pattern, f) for f in repo.files):
        return None
    where = "Cursor rule" if ref.key == "globs" else "Copilot instructions"
    fix, evidence = None, f"checked {len(repo.files)} files"
    prefix = _static_prefix(pattern)
    if prefix:
        base_dir = ref.base if ref.base and not pattern.startswith("**") else ""
        old_dir = posixpath.join(base_dir, prefix) if base_dir else prefix
        moved = history.follow(old_dir, repo)
        if moved:
            new_dir, event = moved
            new_prefix = posixpath.relpath(new_dir, base_dir) if base_dir else new_dir
            new_pattern = new_prefix + pattern[len(prefix) :]
            if any(
                glob_match(posixpath.join(base_dir, new_pattern) if base_dir else new_pattern, f) for f in repo.files
            ):
                fix = Fix(pattern, new_pattern, "high")
                evidence = f"`{prefix}` renamed in {event.commit} on {event.date}"
    message = f"{where} glob `{pattern}` matches no files"
    if fix:
        message += f"; use `{fix.new}`"
    else:
        message += ", so this file is never loaded"
    return Finding(
        agent.path, ref.line, ref.start, ref.start + len(pattern), "CM005", "warning", message, fix, evidence
    )


def _static_prefix(pattern: str) -> str:
    """Leading directories of a glob that hold no wildcard, e.g. ``src/api`` for ``src/api/**/*.py``."""
    parts = []
    for part in pattern.split("/")[:-1]:
        if any(c in part for c in "*?[{"):
            break
        parts.append(part)
    return "/".join(parts)
