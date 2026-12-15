"""Pull candidate references out of Markdown instruction files.

The extractor is deliberately small: it knows about fenced code blocks,
inline code spans, Markdown links, ``@path`` imports (Claude Code, Gemini
CLI) and YAML front matter. Everything it returns carries an exact line and
column span so a fix can rewrite just that text.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

SHELL_LANGS = {
    "",
    "sh",
    "bash",
    "shell",
    "zsh",
    "fish",
    "console",
    "shell-session",
    "terminal",
    "cmd",
    "powershell",
    "ps1",
    "pwsh",
}

FENCE_RE = re.compile(r"^(\s*)(`{3,}|~{3,})\s*([\w+-]*)")
CODE_SPAN_RE = re.compile(r"(`+)(?!`)(.+?)(?<!`)\1(?!`)")
LINK_RE = re.compile(r"(?<!!)\[(?:[^\]\\]|\\.)*\]\(\s*<?([^)\s>]+)>?(?:\s+[\"'][^\"']*[\"'])?\s*\)")
IMAGE_RE = re.compile(r"!\[(?:[^\]\\]|\\.)*\]\(\s*<?([^)\s>]+)>?")
IMPORT_RE = re.compile(r"(?<![\w`/@.])@((?:\.{1,2}/)?[\w.-]+(?:/[\w.-]+)*/?)")
PROMPT_RE = re.compile(r"^\s*(?:\$|>|%|PS>)\s+")
IGNORE_LINE = "ctxmend-ignore"
IGNORE_NEXT = "ctxmend-ignore-next-line"
IGNORE_FILE = "ctxmend-ignore-file"


@dataclass
class Span:
    """A piece of text at an exact position in a file."""

    line: int  # 1-based
    col: int  # 0-based start column
    text: str
    kind: str  # "code" | "shell" | "link" | "import" | "frontmatter"
    key: str = ""  # front matter key, for kind == "frontmatter"
    block: int = -1  # index of the fenced code block this line belongs to

    @property
    def end(self) -> int:
        return self.col + len(self.text)


@dataclass
class Document:
    path: str
    lines: list[str]
    spans: list[Span] = field(default_factory=list)
    frontmatter: dict[str, tuple[int, str]] = field(default_factory=dict)
    ignored_lines: set[int] = field(default_factory=set)
    ignore_all: bool = False


def parse(path: str, text: str) -> Document:
    lines = text.split("\n")
    doc = Document(path=path, lines=lines)
    start = _parse_frontmatter(doc)
    fence: tuple[str, str] | None = None  # (marker, lang)
    block = -1
    ignore_next = False
    for idx in range(start, len(lines)):
        lineno = idx + 1
        line = lines[idx]
        if IGNORE_FILE in line:
            doc.ignore_all = True
        if ignore_next:
            doc.ignored_lines.add(lineno)
            ignore_next = False
        if IGNORE_NEXT in line:
            ignore_next = True
        elif IGNORE_LINE in line:
            doc.ignored_lines.add(lineno)

        m = FENCE_RE.match(line)
        if fence is not None:
            marker, lang = fence
            if m and m.group(2)[0] == marker[0] and len(m.group(2)) >= len(marker) and not m.group(3):
                fence = None
            elif lang in SHELL_LANGS:
                _shell_line(doc, lineno, line, block)
            continue
        if m:
            fence = (m.group(2), m.group(3).lower())
            block += 1
            continue

        for cm in CODE_SPAN_RE.finditer(line):
            content = cm.group(2)
            inner = content.strip()
            offset = cm.start(2) + (len(content) - len(content.lstrip()))
            if inner:
                doc.spans.append(Span(lineno, offset, inner, "code"))
        masked = _mask_code(line)
        for lm in LINK_RE.finditer(masked):
            doc.spans.append(Span(lineno, lm.start(1), lm.group(1), "link"))
        for im in IMAGE_RE.finditer(masked):
            doc.spans.append(Span(lineno, im.start(1), im.group(1), "link"))
        for im in IMPORT_RE.finditer(masked):
            doc.spans.append(Span(lineno, im.start(1), im.group(1), "import"))
    return doc


def _mask_code(line: str) -> str:
    """Blank out inline code so links and imports inside it are not read twice."""
    return CODE_SPAN_RE.sub(lambda m: " " * len(m.group(0)), line)


def _shell_line(doc: Document, lineno: int, line: str, block: int) -> None:
    pm = PROMPT_RE.match(line)
    col = pm.end() if pm else len(line) - len(line.lstrip())
    body = line[col:]
    # Drop trailing comments, which often hold prose.
    hash_at = _comment_start(body)
    if hash_at is not None:
        body = body[:hash_at]
    body = body.rstrip()
    if body:
        doc.spans.append(Span(lineno, col, body, "shell", block=block))


def _comment_start(body: str) -> int | None:
    quote = None
    for i, ch in enumerate(body):
        if quote:
            if ch == quote:
                quote = None
        elif ch in "'\"":
            quote = ch
        elif ch == "#" and (i == 0 or body[i - 1].isspace()):
            return i
    return None


def _parse_frontmatter(doc: Document) -> int:
    """Read simple ``key: value`` YAML front matter. Returns the first body line index."""
    lines = doc.lines
    if not lines or lines[0].strip() != "---":
        return 0
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            key = None
            for j in range(1, idx):
                raw = lines[j]
                km = re.match(r"^([A-Za-z_][\w-]*)\s*:\s*(.*)$", raw)
                if km:
                    key = km.group(1)
                    value = km.group(2)
                    vcol = km.start(2)
                    doc.frontmatter[key] = (j + 1, value)
                    if value.strip():
                        doc.spans.append(Span(j + 1, vcol, value, "frontmatter", key))
                elif key and re.match(r"^\s+-\s+", raw):
                    item = re.match(r"^(\s+-\s+)(.*)$", raw)
                    assert item
                    doc.spans.append(Span(j + 1, item.end(1), item.group(2), "frontmatter", key))
            return idx + 1
    return 0
