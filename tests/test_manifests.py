from ctxmend.manifests import just_recipes, make_targets, npm_scripts, taskfile_tasks
from ctxmend.repo import Repo


def test_package_json_scripts_and_deps(repo):
    repo.write("package.json", '{"scripts": {"build": "tsc"}, "devDependencies": {"@scope/tool": "1"}}')
    repo.commit()
    tasks = npm_scripts(Repo(str(repo.root)), "")
    assert tasks.names == {"build"} and "tool" in tasks.deps


def test_nearest_package_json_wins(repo):
    repo.write("package.json", '{"scripts": {"root": "x"}}')
    repo.write("web/package.json", '{"scripts": {"dev": "vite"}}')
    repo.commit()
    assert npm_scripts(Repo(str(repo.root)), "web/src").names == {"dev"}


def test_make_targets(repo):
    repo.write("Makefile", "VAR := 1\n.PHONY: test lint\ntest lint: deps\n\tpytest\nbuild-%:\n\techo\n")
    repo.commit()
    tasks = make_targets(Repo(str(repo.root)), "")
    assert {"test", "lint", ".PHONY"} <= tasks.names
    assert tasks.complete is False  # pattern rule


def test_make_include_marks_incomplete(repo):
    repo.write("Makefile", "include common.mk\nall:\n\techo\n")
    repo.commit()
    assert make_targets(Repo(str(repo.root)), "").complete is False


def test_justfile(repo):
    repo.write(
        "justfile", "set shell := ['bash']\nalias t := test\n\ntest *args:\n  pytest {{args}}\n\n@fmt:\n  ruff format\n"
    )
    repo.commit()
    assert just_recipes(Repo(str(repo.root)), "").names == {"t", "test", "fmt"}


def test_taskfile(repo):
    repo.write(
        "Taskfile.yml",
        "version: '3'\ntasks:\n  build:\n    cmds: [go build]\n  test:\n    aliases: [t]\n    cmds: [go test]\n",
    )
    repo.commit()
    assert taskfile_tasks(Repo(str(repo.root)), "").names == {"build", "test", "t"}
