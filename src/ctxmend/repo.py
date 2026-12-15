"""What the repository holds right now."""

from __future__ import annotations

import os
import posixpath
import subprocess
from functools import cached_property

SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", ".tox", ".mypy_cache", "dist", "build", "target"}


def git(root: str, *args: str, check: bool = True) -> str:
    result = subprocess.run(
        ["git", "-C", root, "-c", "core.quotepath=off", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if check and result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or f"git {' '.join(args)} failed")
    return result.stdout


class Repo:
    def __init__(self, root: str):
        self.root = os.path.abspath(root)
        self.is_git = self._detect_git()
        if self.is_git:
            top = git(self.root, "rev-parse", "--show-toplevel").strip()
            self.root = os.path.abspath(top)

    def _detect_git(self) -> bool:
        try:
            out = git(self.root, "rev-parse", "--is-inside-work-tree", check=False)
        except FileNotFoundError:
            return False
        return out.strip() == "true"

    @cached_property
    def files(self) -> set[str]:
        if self.is_git:
            out = git(self.root, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
            files = {f for f in out.split("\0") if f}
            # ls-files lists deleted-but-unstaged files too; keep what is on disk.
            return {f for f in files if os.path.lexists(os.path.join(self.root, f))}
        found = set()
        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            rel = os.path.relpath(dirpath, self.root)
            for name in filenames:
                path = name if rel == "." else f"{rel}/{name}"
                found.add(path.replace(os.sep, "/"))
        return found

    @cached_property
    def dirs(self) -> set[str]:
        out = set()
        for f in self.files:
            d = posixpath.dirname(f)
            while d and d not in out:
                out.add(d)
                d = posixpath.dirname(d)
        return out

    def exists(self, path: str) -> bool:
        path = path.rstrip("/")
        if path in ("", "."):
            return True
        if path in self.files or path in self.dirs:
            return True
        return os.path.lexists(os.path.join(self.root, path))

    def read(self, path: str) -> str:
        with open(os.path.join(self.root, path), encoding="utf-8", errors="replace") as fh:
            return fh.read()

    def ignored(self, paths: list[str]) -> set[str]:
        """Return the subset of ``paths`` that git ignores (build output, .env, ...)."""
        if not self.is_git or not paths:
            return set()
        result = subprocess.run(
            ["git", "-C", self.root, "check-ignore", "--no-index", "--stdin", "-z"],
            input="\0".join(paths) + "\0",
            capture_output=True,
            text=True,
        )
        return {p for p in result.stdout.split("\0") if p}

    @cached_property
    def is_shallow(self) -> bool:
        if not self.is_git:
            return False
        return git(self.root, "rev-parse", "--is-shallow-repository", check=False).strip() == "true"
