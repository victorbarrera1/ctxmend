"""Render docs/demo.gif by running real ctxmend commands on a small demo repo.

Usage:  pip install pillow && python scripts/demo_gif.py

The script builds a throwaway git repository whose AGENTS.md and Cursor rule
went stale after a refactor, runs ctxmend on it for real and draws the output
in an animated terminal.
"""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

DEMO = ["ctxmend", "ctxmend fix", "ctxmend"]

AGENTS_MD = """\
# Agent guide

- Run `./scripts/test.sh` before you commit.
- API handlers live in `src/api/routes.py`.
- Setup notes: [docs/setup.md](docs/setup.md)
- Lint with `npm run lint:fix`.
"""

CURSOR_RULE = """\
---
description: API conventions
globs: src/api/**/*.py
---
Keep handlers small. One router per file in `src/api/`.
"""

WIDTH, HEIGHT = 1100, 520
MARGIN, LINE, SIZE = 22, 23, 16
BG, FG, PROMPT, GREY = (24, 26, 33), (230, 232, 238), (126, 211, 133), (140, 146, 160)
RED, YELLOW, GREEN = (240, 113, 120), (229, 192, 123), (126, 211, 133)
FONTS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/Library/Fonts/Menlo.ttc",
    "C:/Windows/Fonts/consola.ttf",
]


def font() -> ImageFont.FreeTypeFont:
    for path in FONTS:
        if Path(path).exists():
            return ImageFont.truetype(path, SIZE)
    return ImageFont.load_default()


def git(repo: Path, *args: str, date: str = "2026-11-03T10:00:00") -> None:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "Dana",
        "GIT_AUTHOR_EMAIL": "dana@example.com",
        "GIT_COMMITTER_NAME": "Dana",
        "GIT_COMMITTER_EMAIL": "dana@example.com",
        "GIT_AUTHOR_DATE": date,
        "GIT_COMMITTER_DATE": date,
    }
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, env=env)


def write(repo: Path, rel: str, text: str) -> None:
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def build_repo(repo: Path) -> None:
    git(repo, "init", "-q", "-b", "main")
    write(repo, "package.json", '{"scripts": {"lint": "eslint .", "test": "vitest"}}\n')
    write(repo, "scripts/test.sh", "#!/bin/sh\nnpm test\n")
    write(repo, "src/api/routes.py", "ROUTES = []\n")
    write(repo, "docs/setup.md", "# Setup\n")
    write(repo, "AGENTS.md", AGENTS_MD)
    write(repo, ".cursor/rules/api.mdc", CURSOR_RULE)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "Initial commit", date="2026-09-14T10:00:00")
    git(repo, "mv", "scripts/test.sh", "scripts/run-tests.sh")
    git(repo, "mv", "src/api", "src/server")
    git(repo, "commit", "-q", "-m", "Rename api package to server", date="2026-11-03T10:00:00")
    git(repo, "rm", "-q", "docs/setup.md")
    git(repo, "commit", "-q", "-m", "Drop old setup notes", date="2026-11-20T10:00:00")


def run(repo: Path, command: str) -> list[str]:
    args = shlex.split(command)
    args = [sys.executable, "-m", "ctxmend", *args[1:]]
    env = {**os.environ, "NO_COLOR": "1", "COLUMNS": "100"}
    env.pop("FORCE_COLOR", None)
    env.pop("GITHUB_ACTIONS", None)
    result = subprocess.run(args, cwd=repo, capture_output=True, text=True, env=env, encoding="utf-8")
    lines = (result.stdout + result.stderr).rstrip("\n").splitlines()
    return lines


def color(line: str) -> tuple[int, int, int]:
    stripped = line.strip()
    if stripped.startswith("✗") or " error " in f" {stripped} " and stripped[:1].isdigit():
        return RED
    if stripped.startswith("warn") or (stripped[:1].isdigit() and " warn " in stripped):
        return YELLOW
    if stripped.startswith("✓") or stripped.startswith("Fixed"):
        return GREEN
    if line.startswith(" ") and not stripped[:1].isdigit():
        return GREY
    return FG


def frame(lines: list[tuple[str, tuple]], fnt, cursor: bool) -> Image.Image:
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(img)
    for i, c in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        draw.ellipse((MARGIN + i * 22, 12, MARGIN + i * 22 + 12, 24), fill=c)
    visible = lines[-((HEIGHT - 50) // LINE) :]
    y = 44
    for text, col in visible:
        if text.startswith("$ "):
            draw.text((MARGIN, y), "$", font=fnt, fill=PROMPT)
            draw.text((MARGIN + 20, y), text[2:], font=fnt, fill=FG)
        elif " → " in text:
            where, change = text.split("  ", 1)
            old, new = change.split(" → ", 1)
            x = MARGIN
            for part, fill in ((where + "  ", GREY), (old, RED), (" → ", FG), (new, GREEN)):
                draw.text((x, y), part, font=fnt, fill=fill)
                x += fnt.getlength(part)
        else:
            draw.text((MARGIN, y), text, font=fnt, fill=col)
        y += LINE
    if cursor and visible:
        last = visible[-1][0]
        x = MARGIN + (fnt.getlength(last[2:]) + 20 if last.startswith("$ ") else 0)
        draw.rectangle((x + 2, y - LINE + 3, x + 11, y - 3), fill=GREY)
    return img


def main(commands: list[str]) -> None:
    fnt = font()
    frames: list[Image.Image] = []
    durations: list[int] = []
    screen: list[tuple[str, tuple]] = []

    def add(cursor: bool, ms: int) -> None:
        frames.append(frame(screen, fnt, cursor))
        durations.append(ms)

    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "my-app"
        repo.mkdir()
        build_repo(repo)
        for command in commands:
            output = run(repo, command)
            screen.append(("$ ", FG))
            add(True, 500)
            for i in range(2, len(command) + 1, 2):
                screen[-1] = ("$ " + command[:i], FG)
                add(True, 50)
            screen[-1] = ("$ " + command, FG)
            add(True, 400)
            screen.extend((line, color(line)) for line in output)
            screen.append(("", FG))
            add(False, 3200)
            screen.clear()
    screen.append(("$ ", FG))
    add(True, 1500)

    target = Path(__file__).resolve().parent.parent / "docs" / "demo.gif"
    target.parent.mkdir(exist_ok=True)
    palette = [f.quantize(colors=32, method=Image.Quantize.MEDIANCUT) for f in frames]
    palette[0].save(target, save_all=True, append_images=palette[1:], duration=durations, loop=0, optimize=True)
    print(f"{target} ({target.stat().st_size // 1024} KB, {len(frames)} frames)")


if __name__ == "__main__":
    main(sys.argv[1:] or DEMO)
