from ctxmend.history import History
from ctxmend.repo import Repo


def load(repo):
    r = Repo(str(repo.root))
    return r, History.load(r)


def test_follows_a_rename(repo):
    repo.write("scripts/test.sh", "echo test\n")
    repo.commit()
    repo.mv("scripts/test.sh", "scripts/run-tests.sh")
    repo.commit()
    r, h = load(repo)
    new, event = h.follow("scripts/test.sh", r)
    assert new == "scripts/run-tests.sh"
    assert event.date == "2026-03-02" and len(event.commit) == 7


def test_follows_a_chain_of_renames(repo):
    repo.write("a.py", "print('a')\n")
    repo.commit()
    repo.mv("a.py", "b.py")
    repo.commit()
    repo.mv("b.py", "src/c.py")
    repo.commit()
    r, h = load(repo)
    assert h.follow("a.py", r)[0] == "src/c.py"


def test_follows_a_directory_rename(repo):
    for name in ("routes.py", "models.py", "deps.py"):
        repo.write(f"src/api/{name}", f"# {name}\n")
    repo.commit()
    repo.mv("src/api", "src/server")
    repo.commit()
    r, h = load(repo)
    assert h.follow("src/api/", r)[0] == "src/server"


def test_deleted_paths(repo):
    repo.write("docs/old.md", "old\n")
    repo.write("keep.md", "keep\n")
    repo.commit()
    repo.rm("docs/old.md")
    repo.commit()
    r, h = load(repo)
    assert h.follow("docs/old.md", r) is None
    assert h.deletion("docs/old.md") is not None
    assert h.existed("docs/old.md") and h.existed("docs")
    assert not h.existed("never/was.md")


def test_history_is_lazy(repo):
    repo.write("a.md")
    repo.commit()
    r, h = load(repo)
    assert h.commits_read == 0
    h.existed("a.md")
    assert h.commits_read == 1


def test_no_git_means_no_history(tmp_path):
    (tmp_path / "AGENTS.md").write_text("x")
    r = Repo(str(tmp_path))
    h = History.load(r)
    assert not r.is_git and h.follow("a", r) is None and not h.existed("a")
