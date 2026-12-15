import pytest

from ctxmend.checks import check
from ctxmend.discover import find_agent_files
from ctxmend.history import History
from ctxmend.repo import Repo


def run(repo, **kw):
    r = Repo(str(repo.root))
    return check(r, find_agent_files(r.files), History.load(r), **kw)


def codes(report):
    return [(f.file, f.line, f.code) for f in report.findings]


@pytest.fixture
def moved_repo(repo):
    repo.write("scripts/test.sh", "echo test\n")
    for name in ("routes.py", "models.py"):
        repo.write(f"src/api/{name}", f"# {name}\n")
    repo.write("docs/setup.md", "setup\n")
    repo.write("package.json", '{"scripts": {"lint": "eslint .", "build": "tsc"}}')
    repo.commit("init")
    repo.mv("scripts/test.sh", "scripts/run-tests.sh")
    repo.mv("src/api", "src/server")
    repo.commit("move")
    repo.rm("docs/setup.md")
    repo.commit("delete")
    return repo


def test_moved_deleted_and_missing(moved_repo):
    moved_repo.write(
        "AGENTS.md",
        "Run `./scripts/test.sh`.\n"
        "Routes are in `src/api/routes.py`.\n"
        "Read [setup](docs/setup.md).\n"
        "Lint with `npm run lint:fix`.\n"
        "Build with `npm run build`.\n",
    )
    moved_repo.commit("docs")
    report = run(moved_repo)
    assert codes(report) == [
        ("AGENTS.md", 1, "CM001"),
        ("AGENTS.md", 2, "CM001"),
        ("AGENTS.md", 3, "CM002"),
        ("AGENTS.md", 4, "CM004"),
    ]
    first = report.findings[0]
    assert first.fix.old == "./scripts/test.sh" and first.fix.new == "./scripts/run-tests.sh"
    assert first.fix.confidence == "high"
    assert report.findings[1].fix.new == "src/server/routes.py"


def test_relative_paths_from_nested_files(moved_repo):
    moved_repo.write("docs/AGENTS.md", "See [routes](../src/api/routes.py).\n")
    moved_repo.commit()
    report = run(moved_repo)
    assert report.findings[0].fix.new == "../src/server/routes.py"


def test_cursor_glob_fix_from_history(moved_repo):
    moved_repo.write(".cursor/rules/api.mdc", "---\nglobs: src/api/**/*.py\n---\nUse `src/api/`.\n")
    moved_repo.commit()
    report = run(moved_repo)
    glob = [f for f in report.findings if f.code == "CM005"][0]
    assert glob.severity == "warning"
    assert glob.fix.new == "src/server/**/*.py"
    assert [f.fix.new for f in report.findings if f.code == "CM001"] == ["src/server/"]


def test_clean_repo_has_no_findings(repo):
    repo.write("src/app.py")
    repo.write("Makefile", "test:\n\tpytest\n")
    repo.write("AGENTS.md", "Edit `src/app.py`, then run `make test`. See https://example.com/a/b.md.\n")
    repo.commit()
    report = run(repo)
    assert report.findings == [] and report.refs_checked >= 2


def test_unknown_paths_without_evidence_are_not_flagged(repo):
    repo.write("src/app.py")
    repo.write(
        "AGENTS.md",
        "Send `application/json`. Use `actions/checkout`. Config goes in `~/.config/tool.json`.\n"
        "Make `output/report.json` when done. Each lib has a `pyproject.toml`.\n",
    )
    repo.write("libs/a/pyproject.toml")
    repo.commit()
    assert run(repo).findings == []


def test_missing_file_in_existing_directory_is_a_warning(repo):
    repo.write("src/app.py")
    repo.write("src/server.py")
    repo.write("AGENTS.md", "Start at `src/main.py`.\n")
    repo.commit()
    [finding] = run(repo).findings
    assert finding.code == "CM003" and finding.severity == "warning"


def test_gitignored_paths_are_fine(repo):
    repo.write(".gitignore", "dist/\n.env\n")
    repo.write("src/app.py")
    repo.write("AGENTS.md", "Never commit `.env`; build output goes to `dist/bundle.js`.\n")
    repo.commit()
    assert run(repo).findings == []


def test_lines_that_mention_old_paths_on_purpose(moved_repo):
    moved_repo.write("AGENTS.md", "`src/api/` was renamed; never recreate `docs/setup.md`.\n")
    moved_repo.commit()
    assert run(moved_repo).findings == []


def test_ignore_comment_and_codes(moved_repo):
    moved_repo.write("AGENTS.md", "`./scripts/test.sh` <!-- ctxmend-ignore -->\n`npm run lint:fix`\n")
    moved_repo.commit()
    assert codes(run(moved_repo)) == [("AGENTS.md", 2, "CM004")]
    assert run(moved_repo, ignore=("CM004",)).findings == []


def test_monorepo_script_in_another_package_is_a_warning(repo):
    repo.write("package.json", '{"scripts": {"build": "turbo build"}}')
    repo.write("packages/web/package.json", '{"scripts": {"dev": "vite"}, "devDependencies": {"tsx": "4"}}')
    repo.write("AGENTS.md", "Run `pnpm dev` and `pnpm tsx scripts/x.ts`.\n")
    repo.commit()
    [finding] = run(repo).findings
    assert finding.code == "CM004" and finding.severity == "warning"
    assert "packages/web/package.json" in finding.message


def test_closest_script_is_a_guess(repo):
    repo.write("package.json", '{"scripts": {"typecheck": "tsc"}}')
    repo.write("AGENTS.md", "Run `npm run type-check`.\n")
    repo.commit()
    [finding] = run(repo).findings
    assert finding.fix.new == "typecheck" and finding.fix.confidence == "medium"
