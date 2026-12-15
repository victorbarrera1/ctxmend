"""Turn extracted spans into typed references: paths, task names and globs."""

from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass

from ctxmend.discover import AgentFile
from ctxmend.markdown import Document, Span

KNOWN_EXTS = {
    "py",
    "pyi",
    "ipynb",
    "js",
    "mjs",
    "cjs",
    "jsx",
    "ts",
    "mts",
    "cts",
    "tsx",
    "json",
    "jsonc",
    "json5",
    "md",
    "mdx",
    "mdc",
    "rst",
    "txt",
    "yml",
    "yaml",
    "toml",
    "ini",
    "cfg",
    "conf",
    "env",
    "sh",
    "bash",
    "zsh",
    "fish",
    "ps1",
    "bat",
    "go",
    "rs",
    "java",
    "kt",
    "kts",
    "scala",
    "rb",
    "php",
    "cs",
    "fs",
    "vb",
    "c",
    "h",
    "cc",
    "cpp",
    "hpp",
    "cxx",
    "m",
    "mm",
    "swift",
    "dart",
    "lua",
    "r",
    "jl",
    "ex",
    "exs",
    "erl",
    "hs",
    "ml",
    "clj",
    "sql",
    "prisma",
    "graphql",
    "gql",
    "proto",
    "html",
    "htm",
    "css",
    "scss",
    "sass",
    "less",
    "vue",
    "svelte",
    "astro",
    "xml",
    "svg",
    "csv",
    "lock",
    "gradle",
    "tf",
    "tfvars",
    "hcl",
    "nix",
    "dockerfile",
    "mk",
    "cmake",
    "sol",
    "zig",
    "wasm",
    "pdf",
    "png",
    "jpg",
    "jpeg",
    "gif",
    "webp",
    "ico",
}
KNOWN_NAMES = {
    "Makefile",
    "makefile",
    "GNUmakefile",
    "Dockerfile",
    "Containerfile",
    "justfile",
    "Justfile",
    "Taskfile.yml",
    "Procfile",
    "Gemfile",
    "Rakefile",
    "Brewfile",
    "Vagrantfile",
    "Jenkinsfile",
    "LICENSE",
    "CODEOWNERS",
}

SCRIPT_RUNNERS = {"npm", "pnpm", "yarn", "bun", "make", "just", "task"}
PATH_EXECUTORS = {
    "python",
    "python3",
    "py",
    "node",
    "deno",
    "bun",
    "bash",
    "sh",
    "zsh",
    "source",
    ".",
    "cat",
    "less",
    "open",
    "code",
    "vim",
    "nano",
    "ruby",
    "perl",
    "php",
    "go",
    "cargo",
    "pytest",
    "ruff",
    "mypy",
    "black",
    "eslint",
    "prettier",
    "tsc",
    "tsx",
    "ts-node",
    "vitest",
    "jest",
    "uv",
    "poetry",
    "docker",
    "docker-compose",
    "kubectl",
    "terraform",
    "cp",
    "mv",
    "rm",
    "ls",
    "cd",
    "git",
    "chmod",
    "pre-commit",
    "psql",
    "sqlite3",
    "npx",
    "pnpx",
    "bunx",
    "uvx",
    "pipx",
    "pip",
    "pip3",
    "make",
}

NPM_FLAGS_SKIP = {"-w", "--workspace", "--workspaces", "-ws", "--prefix", "-C", "--include-workspace-root"}
PNPM_FLAGS_SKIP = {"-F", "--filter", "-r", "--recursive", "-C", "--dir", "-w", "--workspace-root"}
YARN_FLAGS_SKIP = {"--cwd", "workspace", "workspaces"}
PNPM_BUILTINS = {
    "add",
    "install",
    "i",
    "update",
    "up",
    "upgrade",
    "remove",
    "rm",
    "uninstall",
    "un",
    "link",
    "ln",
    "unlink",
    "import",
    "rebuild",
    "rb",
    "prune",
    "fetch",
    "patch",
    "patch-commit",
    "patch-remove",
    "audit",
    "list",
    "ls",
    "outdated",
    "why",
    "licenses",
    "exec",
    "dlx",
    "create",
    "init",
    "publish",
    "pack",
    "store",
    "root",
    "bin",
    "setup",
    "env",
    "config",
    "c",
    "server",
    "deploy",
    "doctor",
    "help",
    "dedupe",
    "approve-builds",
    "self-update",
    "ignored-builds",
    "cat-file",
    "cat-index",
    "find-hash",
    "install-test",
    "it",
    "recursive",
    "multi",
    "m",
    "-v",
    "--version",
}
YARN_BUILTINS = {
    "add",
    "install",
    "remove",
    "upgrade",
    "up",
    "upgrade-interactive",
    "why",
    "workspace",
    "workspaces",
    "dlx",
    "exec",
    "init",
    "info",
    "config",
    "cache",
    "constraints",
    "dedupe",
    "link",
    "unlink",
    "npm",
    "pack",
    "patch",
    "patch-commit",
    "plugin",
    "rebuild",
    "set",
    "version",
    "bin",
    "node",
    "explain",
    "global",
    "import",
    "list",
    "login",
    "logout",
    "outdated",
    "owner",
    "policies",
    "publish",
    "tag",
    "team",
    "generate-lock-entry",
    "licenses",
    "autoclean",
    "check",
    "create",
    "audit",
    "help",
    "search",
    "stage",
    "unplug",
    "sdks",
}


@dataclass
class PathRef:
    span: Span
    start: int  # absolute column in the line
    core: str  # cleaned path text, exactly as written at [start, start+len)
    bases: tuple[str, ...]  # directories to resolve against, most specific first
    trailing_slash: bool = False

    @property
    def line(self) -> int:
        return self.span.line


@dataclass
class TaskRef:
    span: Span
    start: int
    name: str
    runner: str  # npm | pnpm | yarn | bun | make | just | task
    cwd: str  # repo-relative directory the command runs from
    makefile: str | None = None

    @property
    def line(self) -> int:
        return self.span.line


@dataclass
class GlobRef:
    span: Span
    start: int
    pattern: str
    base: str
    key: str

    @property
    def line(self) -> int:
        return self.span.line


Ref = PathRef | TaskRef | GlobRef

_TRAIL = ".,;:!?)]}'\""
_LINE_SUFFIX = re.compile(r"(?::\d+){1,2}$|#L\d+(?:-L?\d+)?$")
_VERSIONISH = re.compile(r"^v?\d+(?:\.\d+)+[\w.-]*$")
_BAD_CHARS = set("<>{}[]()*?|$`\\ \t=,;\"'")


def clean_path(text: str) -> tuple[str, int] | None:
    """Return ``(core, offset)`` when ``text`` looks like a repo path, else ``None``."""
    start, end = 0, len(text)
    while start < end and text[start] in "\"'(":
        start += 1
    while end > start and text[end - 1] in _TRAIL:
        end -= 1
    core = text[start:end]
    m = _LINE_SUFFIX.search(core)
    if m:
        core = core[: m.start()]
    if "#" in core:
        core = core.split("#", 1)[0]
    if "?" in core and not core.startswith("?"):
        core = core.split("?", 1)[0]
    if not core or len(core) > 240:
        return None
    if "://" in core or core.startswith(("mailto:", "tel:", "data:", "#")):
        return None
    if core.startswith(("/", "~", "$", "-", "@", "%")) or ":" in core:
        return None
    if any(c in _BAD_CHARS for c in core) or "..." in core or "//" in core:
        return None
    if _VERSIONISH.match(core.split("/", 1)[0]) or core.replace(".", "").isdigit():
        return None
    stripped = core[2:] if core.startswith("./") else core
    if not stripped or stripped in {".", ".."}:
        return None
    has_slash = "/" in stripped.rstrip("/")
    name = posixpath.basename(stripped.rstrip("/"))
    ext = name.rsplit(".", 1)[-1].lower() if "." in name[1:] else ""
    if not has_slash and not stripped.endswith("/") and ext not in KNOWN_EXTS and name not in KNOWN_NAMES:
        return None
    if not has_slash and stripped.endswith("/") and not re.match(r"^[\w.-]+/$", stripped):
        return None
    # Bare dotted identifiers like ``os.path`` or ``config.ts`` are fine;
    # ``foo.bar`` with an unknown extension was rejected above.
    return core, start


def tokenize_shell(text: str) -> list[tuple[str, int, int]]:
    """Split a shell line into ``(token, start, end)`` keeping positions.

    Operators ``&&``, ``||``, ``;``, ``|`` and ``&`` become their own tokens.
    Quotes are removed from the token value; positions point at the unquoted
    content when the whole token was quoted.
    """
    out: list[tuple[str, int, int]] = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c.isspace():
            i += 1
            continue
        if text.startswith(("&&", "||"), i):
            out.append((text[i : i + 2], i, i + 2))
            i += 2
            continue
        if c in ";|&()":
            out.append((c, i, i + 1))
            i += 1
            continue
        start = i
        buf = []
        quoted_whole = c in "'\""
        while i < n and not text[i].isspace() and text[i] not in ";|&()":
            ch = text[i]
            if ch in "'\"":
                close = text.find(ch, i + 1)
                if close == -1:
                    close = n
                buf.append(text[i + 1 : close])
                i = close + 1
            else:
                buf.append(ch)
                i += 1
        token = "".join(buf)
        if quoted_whole and len(token) == i - start - 2:
            out.append((token, start + 1, i - 1))
        else:
            out.append((token, start, i))
    return out


def _split_commands(tokens: list[tuple[str, int, int]]) -> list[list[tuple[str, int, int]]]:
    cmds, cur = [], []
    for tok in tokens:
        if tok[0] in {"&&", "||", ";", "|", "&", "(", ")"}:
            if cur:
                cmds.append(cur)
            cur = []
        else:
            cur.append(tok)
    if cur:
        cmds.append(cur)
    return cmds


def _strip_env(cmd: list[tuple[str, int, int]]) -> list[tuple[str, int, int]]:
    i = 0
    while i < len(cmd) and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", cmd[i][0]):
        i += 1
    if i < len(cmd) and cmd[i][0] in {"sudo", "time", "env", "exec", "nohup"}:
        i += 1
    return cmd[i:]


def looks_like_command(text: str) -> bool:
    first = text.split(None, 1)[0] if text.split() else ""
    if first in SCRIPT_RUNNERS:
        return True
    if " " not in text.strip():
        return False
    return first in PATH_EXECUTORS or first.startswith("./") or ("/" in first and clean_path(first) is not None)


def refs_from_shell(span: Span, cwd: str, bases: tuple[str, ...]) -> tuple[list[Ref], str]:
    """References in one shell line, and the working directory after it (``cd``)."""
    refs: list[Ref] = []
    tokens = tokenize_shell(span.text)
    for cmd in _split_commands(tokens):
        cmd = _strip_env(cmd)
        if not cmd:
            continue
        word = cmd[0][0]
        if word == "cd" and len(cmd) >= 2:
            target = cmd[1][0]
            if clean_path(target + "/") or re.match(r"^[\w.-]+$", target):
                new = posixpath.normpath(posixpath.join(cwd, target))
                if not new.startswith(".."):
                    cwd = "" if new == "." else new
            continue
        task = _task_from_command(cmd, cwd)
        if task is not None:
            name, tok_start, runner, run_cwd, makefile = task
            refs.append(TaskRef(span, span.col + tok_start, name, runner, run_cwd, makefile))
        # Path-like arguments (and ./script as the command itself).
        cmd_bases = tuple(dict.fromkeys((cwd, *bases)))
        start_at = 0 if word.startswith("./") or "/" in word else 1
        for tok, s, _e in cmd[start_at:]:
            if tok.startswith("-") or "=" in tok:
                continue
            if "/" not in tok and start_at == 1 and word not in PATH_EXECUTORS:
                continue
            cleaned = clean_path(tok)
            if cleaned:
                core, off = cleaned
                refs.append(PathRef(span, span.col + s + off, core, cmd_bases, core.endswith("/")))
    return refs, cwd


def _task_from_command(cmd, cwd):
    args = [t[0] for t in cmd]
    runner = args[0]
    if runner not in SCRIPT_RUNNERS:
        return None
    rest = cmd[1:]
    names = [t[0] for t in rest]
    if runner == "npm":
        if NPM_FLAGS_SKIP & set(names) or not names:
            return None
        sub = names[0]
        if sub in {"run", "run-script", "rum", "urn"}:
            pos = _first_positional(rest[1:])
            return (pos[0], pos[1], "npm", cwd, None) if pos else None
        if sub in {"test", "t", "tst"}:
            return ("test", rest[0][1], "npm", cwd, None)
        return None
    if runner == "pnpm":
        if PNPM_FLAGS_SKIP & set(names):
            return None
        pos = _first_positional(rest)
        if not pos:
            return None
        if pos[0] == "run":
            idx = [t[0] for t in rest].index("run")
            pos = _first_positional(rest[idx + 1 :])
            return (pos[0], pos[1], "pnpm", cwd, None) if pos else None
        if pos[0] in PNPM_BUILTINS or "/" in pos[0] or "." in pos[0]:
            return None
        return (pos[0], pos[1], "pnpm", cwd, None)
    if runner == "yarn":
        if YARN_FLAGS_SKIP & set(names):
            return None
        pos = _first_positional(rest)
        if not pos:
            return None
        if pos[0] == "run":
            idx = [t[0] for t in rest].index("run")
            pos = _first_positional(rest[idx + 1 :])
            return (pos[0], pos[1], "yarn", cwd, None) if pos else None
        if pos[0] in YARN_BUILTINS or "/" in pos[0] or "." in pos[0]:
            return None
        return (pos[0], pos[1], "yarn", cwd, None)
    if runner == "bun":
        if len(names) >= 2 and names[0] == "run" and "--filter" not in names:
            pos = _first_positional(rest[1:])
            if pos and "/" not in pos[0] and "." not in pos[0]:
                return (pos[0], pos[1], "bun", cwd, None)
        return None
    if runner == "make":
        run_cwd, makefile = cwd, None
        i = 0
        while i < len(rest):
            tok = rest[i][0]
            if tok in {"-C", "--directory"} and i + 1 < len(rest):
                run_cwd = posixpath.normpath(posixpath.join(cwd, rest[i + 1][0]))
                run_cwd = "" if run_cwd == "." else run_cwd
                i += 2
                continue
            if tok in {"-f", "--file", "--makefile"} and i + 1 < len(rest):
                makefile = rest[i + 1][0]
                i += 2
                continue
            if tok.startswith("-") or "=" in tok:
                i += 1
                continue
            return (tok, rest[i][1], "make", run_cwd, makefile)
        return None
    if runner == "just":
        if any(n in {"-f", "--justfile", "-d", "--working-directory", "--list", "-l"} for n in names):
            return None
        pos = _first_positional(rest)
        if pos and "/" not in pos[0]:
            return (pos[0], pos[1], "just", cwd, None)
        return None
    if runner == "task":
        if any(n in {"-t", "--taskfile", "-d", "--dir", "--list", "-l", "--list-all", "-a"} for n in names):
            return None
        pos = _first_positional(rest)
        if pos and "/" not in pos[0]:
            return (pos[0], pos[1], "task", cwd, None)
    return None


_TASK_NAME = re.compile(r"^[A-Za-z0-9_][\w:.@/+-]*$")
_PLACEHOLDERS = {"x", "y", "foo", "bar", "baz", "name", "script", "target", "task", "cmd", "command", "recipe"}


def _first_positional(rest):
    for tok, s, _e in rest:
        if tok.startswith("-"):
            continue
        if not _TASK_NAME.match(tok) or tok.lower() in _PLACEHOLDERS or (len(tok) == 1 and tok.isupper()):
            return None
        return tok, s
    return None


def extract_refs(doc: Document, agent: AgentFile) -> list[Ref]:
    file_dir = agent.directory
    base = agent.base_dir
    # Links resolve from the file itself; code and commands usually mean the
    # project root the agent works in.
    link_bases = tuple(dict.fromkeys((file_dir, base, "")))
    bases = tuple(dict.fromkeys((base, file_dir, "")))
    refs: list[Ref] = []
    block_cwd: dict[int, str] = {}
    for span in doc.spans:
        if span.line in doc.ignored_lines:
            continue
        if span.kind == "frontmatter":
            if span.key in {"globs", "applyTo"}:
                refs.extend(_globs(span, base if span.key == "globs" else ""))
            continue
        if span.kind == "shell":
            found, block_cwd[span.block] = refs_from_shell(span, block_cwd.get(span.block, base), bases)
            refs.extend(found)
            continue
        if span.kind == "code":
            if looks_like_command(span.text):
                refs.extend(refs_from_shell(span, base, bases)[0])
                continue
        cleaned = clean_path(span.text)
        if cleaned:
            core, off = cleaned
            use = link_bases if span.kind == "link" else bases
            refs.append(PathRef(span, span.col + off, core, use, core.endswith("/")))
    return refs


def _globs(span: Span, base: str) -> list[GlobRef]:
    out = []
    text = span.text
    pos = 0
    for part in re.split(r"(,)", text):
        if part != ",":
            raw = part
            stripped = raw.strip().strip("[]").strip().strip("\"'").strip()
            if stripped:
                offset = text.find(stripped, pos)
                out.append(GlobRef(span, span.col + offset, stripped, base, span.key))
        pos += len(part)
    return out
