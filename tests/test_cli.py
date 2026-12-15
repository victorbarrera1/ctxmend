import json

from ctxmend.cli import main


def setup(repo):
    repo.write("old.py", "print()\n")
    repo.commit()
    repo.mv("old.py", "new.py")
    repo.commit()
    repo.write("AGENTS.md", "Edit `old.py`.\n")
    repo.commit()


def test_check_exit_codes(repo, capsys, monkeypatch):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    setup(repo)
    assert main(["check", str(repo.root)]) == 1
    out = capsys.readouterr().out
    assert "`old.py` was moved to `new.py`" in out and "ctxmend fix" in out
    assert main([str(repo.root), "--fail-on", "never"]) == 0


def test_json_output(repo, capsys):
    setup(repo)
    main(["check", str(repo.root), "--format", "json"])
    data = json.loads(capsys.readouterr().out)
    assert data["summary"] == {"errors": 1, "warnings": 0, "fixable": 1}
    assert data["findings"][0]["fix"] == {"old": "old.py", "new": "new.py", "confidence": "high"}
    assert data["findings"][0]["column"] == 7


def test_github_output_and_step_summary(repo, capsys, monkeypatch, tmp_path):
    setup(repo)
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    assert main([str(repo.root)]) == 1
    out = capsys.readouterr().out
    assert out.startswith("::error file=AGENTS.md,line=1,col=7")
    assert "| `AGENTS.md` | 1 |" in summary.read_text()


def test_fix_command(repo, capsys):
    setup(repo)
    assert main(["fix", str(repo.root)]) == 0
    out = capsys.readouterr().out
    assert "AGENTS.md:1  old.py → new.py" in out
    assert "Fixed 1 reference in 1 file." in out
    assert repo.read("AGENTS.md") == "Edit `new.py`.\n"
    assert main(["check", str(repo.root)]) == 0


def test_fix_dry_run_with_diff(repo, capsys):
    setup(repo)
    assert main(["fix", "--dry-run", "--diff", str(repo.root)]) == 0
    out = capsys.readouterr().out
    assert "-Edit `old.py`." in out and "+Edit `new.py`." in out
    assert "Would fix 1 reference in 1 file." in out
    assert repo.read("AGENTS.md") == "Edit `old.py`.\n"


def test_list_command(repo, capsys):
    setup(repo)
    repo.write(".cursor/rules/x.mdc", "---\nalwaysApply: true\n---\nHello\n")
    assert main(["list", str(repo.root)]) == 0
    out = capsys.readouterr().out
    assert "AGENTS.md" in out and "cursor" in out and "2 files" in out


def test_no_agent_files(repo, capsys):
    repo.write("README.md")
    repo.commit()
    assert main([str(repo.root), "--format", "text"]) == 0
    assert "No agent instruction files found" in capsys.readouterr().out
