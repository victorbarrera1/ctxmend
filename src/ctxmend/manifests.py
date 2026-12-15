"""Read the task names that package.json, Makefiles, justfiles and Taskfiles define."""

from __future__ import annotations

import json
import posixpath
import re
from dataclasses import dataclass, field

from ctxmend.repo import Repo

MAKEFILE_NAMES = ("GNUmakefile", "makefile", "Makefile")
JUSTFILE_NAMES = ("justfile", "Justfile", ".justfile")
TASKFILE_NAMES = ("Taskfile.yml", "Taskfile.yaml", "taskfile.yml", "taskfile.yaml")

MAKE_TARGET_RE = re.compile(r"^([^\s:#=][^:#=]*?)\s*::?(?!=)")
JUST_RECIPE_RE = re.compile(r"^@?([A-Za-z_][\w-]*)(?:\s+[^:=]*?)?\s*:(?!=)")
JUST_ALIAS_RE = re.compile(r"^alias\s+([\w-]+)\s*:=")


@dataclass
class Tasks:
    manifest: str  # repo-relative path of the file the names came from
    names: set[str]
    complete: bool  # False when the file includes others we do not read
    deps: set[str] = field(default_factory=set)  # package.json dependencies (their bins)


def _nearest(repo: Repo, start: str, names: tuple[str, ...]) -> str | None:
    d = start
    while True:
        for name in names:
            cand = posixpath.join(d, name) if d else name
            if cand in repo.files or repo.exists(cand) and not repo.is_git:
                return cand
        if not d:
            return None
        d = posixpath.dirname(d)


def npm_scripts(repo: Repo, cwd: str) -> Tasks | None:
    path = _nearest(repo, cwd, ("package.json",))
    if not path:
        return None
    cache = repo.__dict__.setdefault("_package_json", {})
    if path not in cache:
        try:
            cache[path] = json.loads(repo.read(path))
        except (OSError, ValueError):
            cache[path] = None
    data = cache[path]
    if not isinstance(data, dict):
        return None
    scripts = data.get("scripts") or {}
    deps: set[str] = set()
    for key in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies"):
        section = data.get(key)
        if isinstance(section, dict):
            deps.update(name.rsplit("/", 1)[-1] for name in section)
    return Tasks(path, set(scripts) if isinstance(scripts, dict) else set(), True, deps)


def other_definitions(repo: Repo, runner: str, name: str, skip: str) -> list[str]:
    """Other manifests in the repo (workspace packages) that define ``name``."""
    found = []
    if runner in {"npm", "pnpm", "yarn", "bun"}:
        manifests = sorted(f for f in repo.files if posixpath.basename(f) == "package.json" and f != skip)
        for path in manifests:
            if "node_modules/" in path:
                continue
            tasks = npm_scripts(repo, posixpath.dirname(path))
            if tasks and tasks.manifest == path and name in tasks.names:
                found.append(path)
    elif runner == "make":
        for path in sorted(f for f in repo.files if posixpath.basename(f) in MAKEFILE_NAMES and f != skip):
            tasks = make_targets(repo, posixpath.dirname(path))
            if tasks and name in tasks.names:
                found.append(path)
    return found


def make_targets(repo: Repo, cwd: str, makefile: str | None = None) -> Tasks | None:
    if makefile:
        path = posixpath.normpath(posixpath.join(cwd, makefile))
        if not repo.exists(path):
            return None
    else:
        path = None
        for name in MAKEFILE_NAMES:
            cand = posixpath.join(cwd, name) if cwd else name
            if repo.exists(cand):
                path = cand
                break
        if path is None:
            return None
    try:
        text = repo.read(path)
    except OSError:
        return None
    names, complete = set(), True
    for raw in _join_continuations(text):
        if raw.startswith(("\t", " ")):
            continue
        if re.match(r"^-?include\s|^sinclude\s", raw):
            complete = False
            continue
        m = MAKE_TARGET_RE.match(raw)
        if not m:
            continue
        for target in m.group(1).split():
            if "%" in target or "$" in target:
                complete = False
            names.add(target)
    return Tasks(path, names, complete)


def _join_continuations(text: str) -> list[str]:
    out, buf = [], ""
    for line in text.splitlines():
        if line.endswith("\\"):
            buf += line[:-1] + " "
            continue
        out.append(buf + line)
        buf = ""
    if buf:
        out.append(buf)
    return out


def just_recipes(repo: Repo, cwd: str) -> Tasks | None:
    path = _nearest(repo, cwd, JUSTFILE_NAMES)
    if not path:
        return None
    try:
        text = repo.read(path)
    except OSError:
        return None
    names, complete = set(), True
    for line in text.splitlines():
        if re.match(r"^(import|mod)\b", line):
            complete = False
            continue
        alias = JUST_ALIAS_RE.match(line)
        if alias:
            names.add(alias.group(1))
            continue
        if line.startswith((" ", "\t", "#", "[")) or re.match(r"^(set|export)\s|^[\w-]+\s*:=", line):
            continue
        m = JUST_RECIPE_RE.match(line)
        if m:
            names.add(m.group(1))
    return Tasks(path, names, complete)


def taskfile_tasks(repo: Repo, cwd: str) -> Tasks | None:
    path = _nearest(repo, cwd, TASKFILE_NAMES)
    if not path:
        return None
    try:
        text = repo.read(path)
    except OSError:
        return None
    names, complete, in_tasks, indent = set(), True, False, None
    for line in text.splitlines():
        if re.match(r"^includes\s*:", line):
            complete = False
        if re.match(r"^tasks\s*:", line):
            in_tasks = True
            continue
        if in_tasks:
            if line and not line[0].isspace() and not line.startswith("#"):
                in_tasks = False
                continue
            m = re.match(r"^(\s+)([\w:.-]+|\"[^\"]+\"|'[^']+')\s*:", line)
            if m:
                if indent is None:
                    indent = len(m.group(1))
                if len(m.group(1)) == indent:
                    names.add(m.group(2).strip("\"'"))
                    am = re.search(r"aliases\s*:\s*\[([^\]]*)\]", line)
                    if am:
                        names.update(a.strip().strip("\"'") for a in am.group(1).split(","))
            am = re.match(r"^\s+aliases\s*:\s*\[([^\]]*)\]", line)
            if am:
                names.update(a.strip().strip("\"'") for a in am.group(1).split(","))
    return Tasks(path, names, complete)


def tasks_for(repo: Repo, runner: str, cwd: str, makefile: str | None = None) -> Tasks | None:
    if runner in {"npm", "pnpm", "yarn", "bun"}:
        return npm_scripts(repo, cwd)
    if runner == "make":
        return make_targets(repo, cwd, makefile)
    if runner == "just":
        return just_recipes(repo, cwd)
    if runner == "task":
        return taskfile_tasks(repo, cwd)
    return None


def all_package_names(repo: Repo) -> set[str]:
    """Every dependency and workspace package name in the repo, i.e. what ``pnpm <name>`` may run."""
    cached = repo.__dict__.get("_package_names")
    if cached is not None:
        return cached
    names: set[str] = set()
    for path in repo.files:
        if posixpath.basename(path) != "package.json" or "node_modules/" in path:
            continue
        tasks = npm_scripts(repo, posixpath.dirname(path))
        if tasks and tasks.manifest == path:
            names |= tasks.deps
            data = repo.__dict__["_package_json"].get(path)
            if isinstance(data, dict) and isinstance(data.get("name"), str):
                names.add(data["name"].rsplit("/", 1)[-1])
            if isinstance(data, dict) and isinstance(data.get("bin"), dict):
                names.update(data["bin"])
    repo.__dict__["_package_names"] = names
    return names
