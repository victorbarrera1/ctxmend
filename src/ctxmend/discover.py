"""Find the instruction files that coding agents read."""

from __future__ import annotations

import fnmatch
import posixpath
from dataclasses import dataclass

# (kind, glob) pairs. Globs are matched against repo-relative POSIX paths.
# "**/" also matches zero directories.
AGENT_FILE_PATTERNS: tuple[tuple[str, str], ...] = (
    ("agents", "**/AGENTS.md"),
    ("agents", "**/AGENT.md"),
    ("claude", "**/CLAUDE.md"),
    ("claude", "**/CLAUDE.local.md"),
    ("claude-rules", "**/.claude/rules/**/*.md"),
    ("gemini", "**/GEMINI.md"),
    ("copilot", ".github/copilot-instructions.md"),
    ("copilot-scoped", ".github/instructions/**/*.instructions.md"),
    ("cursor", "**/.cursor/rules/**/*.mdc"),
    ("cursor", "**/.cursor/rules/**/*.md"),
    ("cursor-legacy", "**/.cursorrules"),
    ("windsurf", "**/.windsurfrules"),
    ("windsurf", "**/.windsurf/rules/**/*.md"),
    ("cline", "**/.clinerules"),
    ("cline", "**/.clinerules/**/*.md"),
    ("roo", "**/.roo/rules/**/*.md"),
    ("roo", "**/.roo/rules-*/**/*.md"),
    ("junie", "**/.junie/guidelines.md"),
)

# Directories that hold agent config rather than project code. Commands in a
# file under one of these run from the directory that contains it.
CONFIG_DIRS = (".github", ".cursor", ".claude", ".windsurf", ".clinerules", ".roo", ".junie")


@dataclass(frozen=True)
class AgentFile:
    path: str  # repo-relative POSIX path
    kind: str

    @property
    def directory(self) -> str:
        return posixpath.dirname(self.path)

    @property
    def base_dir(self) -> str:
        """Directory that commands and relative paths in this file start from."""
        parts = self.path.split("/")[:-1]
        for i, part in enumerate(parts):
            if part in CONFIG_DIRS:
                return "/".join(parts[:i])
        return "/".join(parts)


def glob_to_regex(pattern: str) -> str:
    """Translate a gitignore-style glob (with ``**``) to a regex."""
    i, out = 0, []
    while i < len(pattern):
        c = pattern[i]
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("/**", i) and i + 3 == len(pattern):
            out.append("(?:/.*)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif c == "*":
            out.append("[^/]*")
            i += 1
        elif c == "?":
            out.append("[^/]")
            i += 1
        elif c == "{":
            end = pattern.find("}", i)
            if end == -1:
                out.append(r"\{")
                i += 1
            else:
                alts = pattern[i + 1 : end].split(",")
                out.append("(?:" + "|".join(glob_to_regex(a) for a in alts) + ")")
                i = end + 1
        elif c == "[":
            end = pattern.find("]", i)
            if end == -1:
                out.append(r"\[")
                i += 1
            else:
                out.append(fnmatch.translate(pattern[i : end + 1])[4:-3])
                i = end + 1
        else:
            out.append(re_escape(c))
            i += 1
    return "".join(out)


def re_escape(c: str) -> str:
    import re

    return re.escape(c)


_COMPILED: dict[str, object] = {}


def glob_match(pattern: str, path: str) -> bool:
    import re

    rx = _COMPILED.get(pattern)
    if rx is None:
        rx = re.compile(glob_to_regex(pattern) + r"\Z")
        _COMPILED[pattern] = rx
    return bool(rx.match(path))  # type: ignore[attr-defined]


def classify(path: str) -> str | None:
    """Return the agent-file kind of a repo-relative path, or ``None``."""
    for kind, pattern in AGENT_FILE_PATTERNS:
        if glob_match(pattern, path):
            return kind
    return None


def find_agent_files(files: list[str] | set[str], exclude: tuple[str, ...] = ()) -> list[AgentFile]:
    found = []
    for path in sorted(files):
        if any(glob_match(pat, path) for pat in exclude):
            continue
        if "/node_modules/" in f"/{path}" or path.startswith("vendor/"):
            continue
        kind = classify(path)
        if kind:
            found.append(AgentFile(path, kind))
    return found
