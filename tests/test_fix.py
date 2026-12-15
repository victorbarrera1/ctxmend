from ctxmend.checks import check
from ctxmend.discover import find_agent_files
from ctxmend.fix import apply, plan
from ctxmend.history import History
from ctxmend.repo import Repo


def scan(repo):
    r = Repo(str(repo.root))
    return r, check(r, find_agent_files(r.files), History.load(r))


def setup(repo):
    repo.write("scripts/test.sh", "echo test\n")
    repo.write("package.json", '{"scripts": {"typecheck": "tsc"}}')
    repo.commit()
    repo.mv("scripts/test.sh", "scripts/run-tests.sh")
    repo.commit()
    repo.write("AGENTS.md", "Run `scripts/test.sh` then `scripts/test.sh --ci` and `npm run type-check`.\n")
    repo.commit()


def test_fix_applies_history_fixes_only_by_default(repo):
    setup(repo)
    r, report = scan(repo)
    diffs, applied = apply(r.root, plan(report.findings))
    assert len(applied) == 2 and "AGENTS.md" in diffs
    assert repo.read("AGENTS.md") == (
        "Run `scripts/run-tests.sh` then `scripts/run-tests.sh --ci` and `npm run type-check`.\n"
    )


def test_fix_with_guesses(repo):
    setup(repo)
    r, report = scan(repo)
    apply(r.root, plan(report.findings, include_guesses=True))
    assert "npm run typecheck" in repo.read("AGENTS.md")
    _, after = scan(repo)
    assert after.findings == []


def test_dry_run_writes_nothing(repo):
    setup(repo)
    r, report = scan(repo)
    diffs, applied = apply(r.root, plan(report.findings), write=False)
    assert applied and "+Run `scripts/run-tests.sh`" in diffs["AGENTS.md"]
    assert "scripts/test.sh" in repo.read("AGENTS.md")


def test_fix_skips_text_that_changed_since_the_scan(repo):
    setup(repo)
    r, report = scan(repo)
    repo.write("AGENTS.md", "Totally different text now.\n")
    _, applied = apply(r.root, plan(report.findings))
    assert applied == []
    assert repo.read("AGENTS.md") == "Totally different text now.\n"


def test_fix_keeps_crlf_line_endings(repo):
    repo.write("a.sh", "echo\n")
    repo.commit()
    repo.mv("a.sh", "b.sh")
    repo.commit()
    (repo.root / "AGENTS.md").write_bytes(b"Run `a.sh`.\r\nDone.\r\n")
    repo.commit()
    r, report = scan(repo)
    apply(r.root, plan(report.findings))
    assert (repo.root / "AGENTS.md").read_bytes() == b"Run `b.sh`.\r\nDone.\r\n"
