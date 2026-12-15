import pytest

from ctxmend.discover import AgentFile
from ctxmend.markdown import parse
from ctxmend.refs import GlobRef, PathRef, TaskRef, clean_path, extract_refs, tokenize_shell


@pytest.mark.parametrize(
    ("text", "core"),
    [
        ("src/app.py", "src/app.py"),
        ("./scripts/test.sh", "./scripts/test.sh"),
        ("src/app.py:42", "src/app.py"),
        ("docs/guide.md#setup", "docs/guide.md"),
        ("packages/", "packages/"),
        ("pyproject.toml", "pyproject.toml"),
        ("Makefile", "Makefile"),
        ("(src/a.ts)", "src/a.ts"),
    ],
)
def test_clean_path_accepts(text, core):
    assert clean_path(text)[0] == core


@pytest.mark.parametrize(
    "text",
    [
        "https://example.com/a.md",
        "/etc/hosts",
        "~/.config/x.json",
        "$HOME/x.py",
        "src/**/*.ts",
        "<your-file>.py",
        "os.path",
        "1.2.3",
        "v2.0/notes",
        "--help",
        "foo bar.py",
        "runtime/tracer(",
    ],
)
def test_clean_path_rejects(text):
    assert clean_path(text) is None


def test_tokenize_keeps_positions_and_operators():
    toks = tokenize_shell("cd app && npm run 'build:prod' | tee log.txt")
    assert [t[0] for t in toks] == ["cd", "app", "&&", "npm", "run", "build:prod", "|", "tee", "log.txt"]
    text = "cd app && npm run 'build:prod' | tee log.txt"
    _, s, e = toks[5]
    assert text[s:e] == "build:prod"


def refs_of(text, path="AGENTS.md"):
    doc = parse(path, text)
    return extract_refs(doc, AgentFile(path, "agents"))


def tasks(text):
    return [(r.runner, r.name, r.cwd) for r in refs_of(text) if isinstance(r, TaskRef)]


def test_task_commands():
    assert tasks("`npm run lint:fix`") == [("npm", "lint:fix", "")]
    assert tasks("`npm test`") == [("npm", "test", "")]
    assert tasks("`pnpm typecheck`") == [("pnpm", "typecheck", "")]
    assert tasks("`pnpm install`") == []
    assert tasks("`yarn workspace web build`") == []
    assert tasks("`pnpm --filter web build`") == []
    assert tasks("`make -C docs html`") == [("make", "html", "docs")]
    assert tasks("`just fmt`") == [("just", "fmt", "")]
    assert tasks("`bun run dev`") == [("bun", "dev", "")]
    assert tasks("`bun test`") == []


def test_placeholders_are_not_tasks():
    assert tasks("`npm run <script>`") == []
    assert tasks("`pnpm X`") == []


def test_cd_carries_across_lines_of_a_fence():
    text = "```bash\ncd web\npnpm dev\n```\n```sh\npnpm build\n```\n"
    assert tasks(text) == [("pnpm", "dev", "web"), ("pnpm", "build", "")]


def test_paths_in_shell_arguments():
    refs = [
        r.core
        for r in refs_of("```bash\npython scripts/seed.py --db local\n./bin/setup\n```")
        if isinstance(r, PathRef)
    ]
    assert refs == ["scripts/seed.py", "./bin/setup"]


def test_globs_from_frontmatter():
    text = "---\nglobs: src/api/**/*.py, tests/*.py\n---\n"
    doc = parse(".cursor/rules/api.mdc", text)
    refs = extract_refs(doc, AgentFile(".cursor/rules/api.mdc", "cursor"))
    globs = [r for r in refs if isinstance(r, GlobRef)]
    assert [g.pattern for g in globs] == ["src/api/**/*.py", "tests/*.py"]
    line = text.split("\n")[1]
    assert line[globs[1].start : globs[1].start + len("tests/*.py")] == "tests/*.py"
