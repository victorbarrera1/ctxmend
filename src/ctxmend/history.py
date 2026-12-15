"""Read renames and deletions from git history.

This is what lets ctxmend *fix* a stale reference instead of only flagging
it: if ``scripts/test.sh`` was renamed to ``scripts/run-tests.sh`` three
months ago, git already knows the answer.

History is read lazily and in two cheap steps, so a clean repository costs
nothing and a big one stays fast:

1. ``git log --no-renames`` lists when each path was added or removed. This
   only compares trees, so it never reads file contents.
2. Only for the commits that removed a path we care about, ``git diff-tree -M``
   runs rename detection to learn where the path went.
"""

from __future__ import annotations

import posixpath
from collections import Counter
from dataclasses import dataclass, field

from ctxmend.repo import Repo, git


@dataclass(frozen=True)
class Event:
    sha: str
    date: str  # YYYY-MM-DD

    @property
    def commit(self) -> str:
        return self.sha[:7]


@dataclass
class History:
    repo: Repo | None = None
    max_commits: int = 5000
    deleted: dict[str, Event] = field(default_factory=dict)  # path -> newest commit that removed it
    ever: set[str] = field(default_factory=set)
    ever_dirs: set[str] = field(default_factory=set)
    commits_read: int = 0
    _loaded: bool = False
    _renames: dict[str, dict[str, str]] = field(default_factory=dict)  # sha -> {old: new}

    @classmethod
    def load(cls, repo: Repo, max_commits: int = 5000) -> History:
        """Prepare a history reader. Nothing runs until a path is missing."""
        return cls(repo=repo if repo.is_git else None, max_commits=max_commits)

    def _ensure(self) -> None:
        if self._loaded or self.repo is None:
            self._loaded = True
            return
        self._loaded = True
        args = ["log", "--no-renames", "--name-status", "--diff-filter=AD", "--format=@@%H %cs"]
        if self.max_commits:
            args.append(f"--max-count={self.max_commits}")
        out = git(self.repo.root, *args, check=False)
        event = None
        for line in out.splitlines():
            if line.startswith("@@"):
                sha, _, date = line[2:].partition(" ")
                event = Event(sha, date)
                self.commits_read += 1
                continue
            status, _, path = line.partition("\t")
            if not path or event is None:
                continue
            self.ever.add(path)
            if status == "D":
                self.deleted.setdefault(path, event)  # log is newest first
        for path in self.ever:
            d = posixpath.dirname(path)
            while d and d not in self.ever_dirs:
                self.ever_dirs.add(d)
                d = posixpath.dirname(d)

    def renames_in(self, sha: str) -> dict[str, str]:
        """``{old: new}`` for the renames git detects in one commit."""
        if sha not in self._renames:
            mapping: dict[str, str] = {}
            if self.repo is not None:
                out = git(
                    self.repo.root,
                    "diff-tree",
                    "-r",
                    "-M",
                    "-l5000",
                    "--no-commit-id",
                    "--name-status",
                    "--diff-filter=R",
                    sha,
                    check=False,
                )
                for line in out.splitlines():
                    parts = line.split("\t")
                    if len(parts) == 3 and parts[0].startswith("R"):
                        mapping[parts[1]] = parts[2]
            self._renames[sha] = mapping
        return self._renames[sha]

    def existed(self, path: str) -> bool:
        self._ensure()
        path = path.rstrip("/")
        return path in self.ever or path in self.ever_dirs

    def follow(self, path: str, repo: Repo, _depth: int = 0) -> tuple[str, Event] | None:
        """Where did ``path`` (a file or a directory) end up? Follows rename chains."""
        self._ensure()
        path = path.rstrip("/")
        if _depth > 16 or not path:
            return None
        event = self.deleted.get(path)
        if event is not None:
            new = self.renames_in(event.sha).get(path)
            if new is None:
                return None
            if repo.exists(new):
                return new, event
            later = self.follow(new, repo, _depth + 1)
            return (later[0], later[1]) if later else None
        return self._follow_dir(path, repo, _depth)

    def _follow_dir(self, path: str, repo: Repo, depth: int) -> tuple[str, Event] | None:
        prefix = path + "/"
        commits: dict[str, Event] = {}
        for p, e in self.deleted.items():
            if p.startswith(prefix):
                commits.setdefault(e.sha, e)
        if not commits:
            return None
        votes: Counter[str] = Counter()
        when: dict[str, Event] = {}
        # Newest removals first; a handful of commits is enough to see a move.
        for event in sorted(commits.values(), key=lambda e: e.date, reverse=True)[:8]:
            for old, new in self.renames_in(event.sha).items():
                if not old.startswith(prefix):
                    continue
                tail = old[len(prefix) :]
                if not new.endswith("/" + tail):
                    continue
                target = new[: -len(tail) - 1]
                if target and target != path:
                    votes[target] += 1
                    when.setdefault(target, event)
        for target, _count in votes.most_common():
            if repo.exists(target):
                return target, when[target]
            later = self.follow(target, repo, depth + 1)
            if later:
                return later
        return None

    def deletion(self, path: str) -> Event | None:
        self._ensure()
        path = path.rstrip("/")
        if path in self.deleted:
            return self.deleted[path]
        prefix = path + "/"
        events = [e for p, e in self.deleted.items() if p.startswith(prefix)]
        if events and not any(p.startswith(prefix) for p in self.ever if repo_has(self.repo, p)):
            return max(events, key=lambda e: e.date)
        return None


def repo_has(repo: Repo | None, path: str) -> bool:
    return bool(repo and repo.exists(path))
