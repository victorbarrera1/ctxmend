import pytest

from ctxmend.discover import AgentFile, classify, find_agent_files, glob_match


@pytest.mark.parametrize(
    ("path", "kind"),
    [
        ("AGENTS.md", "agents"),
        ("packages/api/AGENTS.md", "agents"),
        ("CLAUDE.md", "claude"),
        ("CLAUDE.local.md", "claude"),
        (".claude/rules/testing.md", "claude-rules"),
        ("GEMINI.md", "gemini"),
        (".github/copilot-instructions.md", "copilot"),
        (".github/instructions/react.instructions.md", "copilot-scoped"),
        (".cursor/rules/api.mdc", "cursor"),
        ("web/.cursor/rules/nested/ui.mdc", "cursor"),
        (".cursorrules", "cursor-legacy"),
        (".windsurfrules", "windsurf"),
        (".windsurf/rules/style.md", "windsurf"),
        (".clinerules", "cline"),
        (".clinerules/general.md", "cline"),
        (".roo/rules-code/style.md", "roo"),
        (".junie/guidelines.md", "junie"),
    ],
)
def test_classify_known_files(path, kind):
    assert classify(path) == kind


@pytest.mark.parametrize("path", ["README.md", "docs/agents.md", ".github/workflows/ci.yml", "src/CLAUDE.py"])
def test_classify_ignores_other_files(path):
    assert classify(path) is None


def test_find_agent_files_skips_node_modules_and_excludes():
    files = {"AGENTS.md", "node_modules/pkg/AGENTS.md", "docs/CLAUDE.md", "vendor/x/AGENTS.md"}
    found = find_agent_files(files, exclude=("docs/**",))
    assert [a.path for a in found] == ["AGENTS.md"]


def test_base_dir_for_config_directories():
    assert AgentFile(".cursor/rules/api.mdc", "cursor").base_dir == ""
    assert AgentFile("web/.cursor/rules/api.mdc", "cursor").base_dir == "web"
    assert AgentFile("packages/api/AGENTS.md", "agents").base_dir == "packages/api"


@pytest.mark.parametrize(
    ("pattern", "path", "expected"),
    [
        ("src/**/*.ts", "src/a/b/c.ts", True),
        ("src/**/*.ts", "src/c.ts", True),
        ("src/**/*.ts", "lib/c.ts", False),
        ("**/*.{ts,tsx}", "app/x.tsx", True),
        ("*.py", "pkg/x.py", False),
        ("docs/[ab].md", "docs/a.md", True),
    ],
)
def test_glob_match(pattern, path, expected):
    assert glob_match(pattern, path) is expected
