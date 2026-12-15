from ctxmend.markdown import parse


def kinds(doc):
    return [(s.line, s.kind, s.text) for s in doc.spans]


def test_code_spans_links_and_imports():
    doc = parse("AGENTS.md", "See `src/app.py` and [the guide](docs/guide.md#setup).\nAlso @docs/rules.md\n")
    assert (1, "code", "src/app.py") in kinds(doc)
    assert (1, "link", "docs/guide.md#setup") in kinds(doc)
    assert (2, "import", "docs/rules.md") in kinds(doc)


def test_columns_point_at_the_text():
    line = "Run `make test` now"
    doc = parse("AGENTS.md", line)
    span = doc.spans[0]
    assert line[span.col : span.end] == "make test"


def test_shell_fences_are_read_other_languages_are_not():
    text = "```bash\n$ npm run build  # compile\n```\n```python\nimport src.app\n```\n"
    doc = parse("AGENTS.md", text)
    assert kinds(doc) == [(2, "shell", "npm run build")]
    assert doc.spans[0].block == 0


def test_email_and_scoped_packages_are_not_imports():
    doc = parse("CLAUDE.md", "Mail me@example.com about the bug.\n")
    assert not doc.spans


def test_ignore_comments():
    text = "<!-- ctxmend-ignore-next-line -->\n`old/path.py`\n`a/b.py` <!-- ctxmend-ignore -->\n"
    doc = parse("AGENTS.md", text)
    assert doc.ignored_lines == {2, 3}


def test_frontmatter_values_become_spans():
    text = "---\ndescription: API\nglobs: src/api/**/*.py, tests/api/*.py\nalwaysApply: false\n---\nBody\n"
    doc = parse(".cursor/rules/api.mdc", text)
    fm = [s for s in doc.spans if s.kind == "frontmatter" and s.key == "globs"]
    assert fm and fm[0].line == 3
    assert doc.frontmatter["alwaysApply"] == (4, "false")
