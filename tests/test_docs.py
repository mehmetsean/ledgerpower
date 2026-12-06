import ast
import re
from pathlib import Path

import ledgerpower
from ledgerpower.flowschema import MAX_ENTRIES, MAX_ERRORS, MAX_VALUES
from ledgerpower.flowsim import (
    MAX_ACTIONS,
    MAX_DEPTH,
    MAX_DIGITS,
    MAX_EXPRESSION,
    MAX_RUN_TEXT,
    MAX_TEXT,
)
from ledgerpower.solutioncheck import MAX_BYTES

ROOT = Path(__file__).resolve().parent.parent
DOCS = [
    ROOT / "README.md",
    ROOT / "SECURITY.md",
    ROOT / "CHANGELOG.md",
    ROOT / "docs" / "local-limits.md",
    ROOT / "docs" / "spec.md",
    ROOT / "docs" / "benchmark.md",
    ROOT / "THIRD_PARTY_NOTICES.md",
    ROOT / "DATA.md",
    ROOT / "docs" / "design.md",
    ROOT / "docs" / "proof.md",
    ROOT / "docs" / "setup.md",
    ROOT / "src" / "ledgerpower" / "schemas" / "README.md",
    *sorted((ROOT / "docs" / "adr").glob("*.md")),
]
PATH_PREFIXES = (
    "docs/",
    "tests/",
    "src/",
    "solution/",
    "component/",
    "tools/",
    "demo/",
    "benchmarks/",
    "connector/",
    "scripts/",
    "formulas/",
    "powerfx/",
    ".config/",
    ".github/",
)
ROOT_FILES = (
    "Makefile",
    "global.json",
    "NuGet.config",
    "requirements-dev.txt",
    "THIRD_PARTY_NOTICES.md",
    "DATA.md",
)
GLOBS = ("*", "<")
BUILD_OUTPUT = (
    "solution/bin",
    "solution/obj",
    "component/out",
    "component/obj",
    "component/.pcf-home",
)
PLANNED = {"spec.md"}


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def make_targets() -> set[str]:
    return set(re.findall(r"(?m)^([a-z][a-z-]*):", read(ROOT / "Makefile")))


def test_docs_list_is_not_empty() -> None:
    assert len(DOCS) >= 5
    assert all(d.is_file() for d in DOCS)


def test_every_named_make_target_exists() -> None:
    targets = make_targets()
    found = 0
    for doc in DOCS:
        if doc.name in PLANNED:
            continue
        for name in re.findall(r"`make ([a-z-]+)", read(doc)):
            found += 1
            assert name in targets, f"{doc.name}: make {name}"
    assert found > 0


def test_every_named_path_exists() -> None:
    found = 0
    for doc in DOCS:
        if doc.name in PLANNED:
            continue
        for token in re.findall(r"`([^`\s]+)`", read(doc)):
            if any(c in token for c in GLOBS) or token.startswith(BUILD_OUTPUT):
                continue
            if token.startswith(PATH_PREFIXES) or token in ROOT_FILES:
                found += 1
                assert (ROOT / token.split("::")[0]).exists(), f"{doc.name}: {token}"
    assert found > 0


def test_every_relative_link_exists() -> None:
    found = 0
    for doc in DOCS:
        for target in re.findall(r"\]\(([^)]+)\)", read(doc)):
            if target.startswith(("http://", "https://", "#")):
                continue
            found += 1
            path = (doc.parent / target.split("#")[0]).resolve()
            assert path.exists(), f"{doc.name}: {target}"
    assert found > 0


def test_workflow_calls_only_make_targets_that_exist() -> None:
    text = read(ROOT / ".github" / "workflows" / "ci.yml")
    steps = re.findall(r"run: make ([a-z-]+)", text)
    assert steps == [
        "node-version",
        "setup",
        "lint",
        "types",
        "dashes",
        "test",
        "solution",
        "connector",
        "flow",
        "settings",
        "version",
        "fx",
        "node-lint",
        "node-types",
        "node-test",
        "node-build",
        "demo-check",
        "node-bench",
        "pack",
        "bench",
        "readme",
    ]
    assert set(steps) <= make_targets()


def test_workflow_runner_covers_every_job() -> None:
    text = read(ROOT / ".github" / "workflows" / "ci.yml")
    runs_on = re.findall(r"(?m)^    runs-on: (.*)$", text)
    jobs = re.findall(r"(?m)^  [a-z]+:$", text.split("\njobs:\n")[1])
    assert len(jobs) == 2
    assert len(runs_on) == 2
    assert runs_on == ["ubuntu-latest", "ubuntu-latest"]
    for word in ("self-hosted", "tuzunko", "repository.private"):
        assert word not in text
    assert text.count("timeout-minutes:") == 2


def test_check_target_runs_every_ci_step() -> None:
    text = read(ROOT / "Makefile")
    line = re.search(r"(?m)^check:(.*)$", text)
    assert line is not None
    wanted = {"lint", "types", "dashes", "test", "node-lint", "node-types"}
    wanted |= {
        "node-test",
        "node-build",
        "solution",
        "connector",
        "flow",
        "settings",
        "version",
        "fx",
        "pack",
        "bench",
        "demo-check",
        "node-bench",
        "readme",
    }
    assert wanted == set(line.group(1).split())


def workflow_steps() -> list[str]:
    text = read(ROOT / ".github" / "workflows" / "ci.yml")
    return re.findall(r"run: make ([a-z-]+)", text)


def test_readme_ci_list_equals_the_workflow_steps() -> None:
    line = re.search(r"The CI workflow runs (.*?)\. ", read(ROOT / "README.md"))
    assert line is not None
    named = re.findall(r"`(?:make )?([a-z-]+)`", line.group(1))
    assert named
    assert sorted(named) == sorted(workflow_steps())


def test_spec_ci_list_equals_the_workflow_steps() -> None:
    spec = read(ROOT / "docs" / "spec.md")
    line = re.search(r"Built today: (.*?)\. No job", spec)
    assert line is not None
    named = re.findall(r"`(?:make )?([a-z-]+)`", line.group(1))
    assert named
    assert sorted(named) == sorted(workflow_steps())


def test_flow_limits_in_the_docs_are_the_code_constants() -> None:
    spec = read(ROOT / "docs" / "spec.md")
    adr = read(ROOT / "docs" / "adr" / "0004-flow-checker-and-model.md")
    for phrase in (
        f"read up to {MAX_BYTES} bytes, and must be a UTF-8 JSON object",
        f"There are 1 to {MAX_ACTIONS} actions",
        f"Inputs nest at most {MAX_DEPTH} deep",
        f"at most {MAX_EXPRESSION} characters, calls at most {MAX_DEPTH} deep, "
        f"numbers of at most {MAX_DIGITS} digits",
        f"-> list[str]`, at most {MAX_ERRORS} entries",
        f"with at most {MAX_ACTIONS} actions",
        f"The schema findings are the first {MAX_ERRORS} of all errors",
        f"more than {MAX_ENTRIES} entries in one of its top level",
        f"more than {MAX_VALUES} values in all",
    ):
        assert phrase in spec, phrase
    assert f"A `concat` or `toLower` result has at most {MAX_TEXT} characters" in adr
    assert f"are text have at most {MAX_RUN_TEXT} characters in total" in adr
    variable = (
        ROOT
        / "solution/src/environmentvariabledefinitions/tzk_approvalthresholdcents"
        / "environmentvariabledefinition.xml"
    )
    assert "<defaultvalue>100000</defaultvalue>" in read(variable)
    assert "(default 100000 cents, an example number)" in adr


def test_spec_names_the_flow_rules() -> None:
    spec = read(ROOT / "docs" / "spec.md")
    line = re.search(r"The rule names are (.*?)\. These are", spec)
    assert line is not None
    named = set(re.findall(r"`([a-z-]+)`", line.group(1)))
    tree = ast.parse(read(ROOT / "src" / "ledgerpower" / "flowcheck.py"))
    used = {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and re.fullmatch(r"flow-[a-z-]+", node.value)
    }
    assert len(used) == 15
    assert named == used


def test_spec_names_the_connector_rules() -> None:
    spec = read(ROOT / "docs" / "spec.md")
    line = re.search(r"Its rules are called (.*?)\. Each file", spec)
    assert line is not None
    named = set(re.findall(r"`([a-z-]+)`", line.group(1)))
    tree = ast.parse(read(ROOT / "src" / "ledgerpower" / "connectorcheck.py"))
    used = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        func = node.func
        rule = node.args[0]
        if (
            isinstance(func, ast.Attribute)
            and func.attr == "add"
            and isinstance(rule, ast.Constant)
            and re.fullmatch(r"[a-z-]+", str(rule.value))
        ):
            used.add(rule.value)
    assert len(used) > 5
    assert named == used


def test_spec_rule_names_are_the_checker_rule_names() -> None:
    spec = read(ROOT / "docs" / "spec.md")
    line = re.search(r"Its rule names are (.*?)\. It reads", spec)
    assert line is not None
    named = set(re.findall(r"`([a-z-]+)`", line.group(1)))
    tree = ast.parse(read(ROOT / "src" / "ledgerpower" / "solutioncheck.py"))
    used = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or len(node.args) < 2:
            continue
        func = node.func
        is_add = isinstance(func, ast.Attribute) and func.attr == "add"
        is_finding = isinstance(func, ast.Name) and func.id == "Finding"
        rule = node.args[1]
        if (is_add or is_finding) and isinstance(rule, ast.Constant):
            used.add(rule.value)
    assert len(named) == 24
    assert named == used


def test_spec_module_heading_lists_every_built_module() -> None:
    spec = read(ROOT / "docs" / "spec.md")
    line = re.search(r"(?m)^## Modules and typed public APIs \(built: (.*)\)$", spec)
    assert line is not None
    named = set(re.findall(r"`([a-z_]+\.py)`", line.group(1)))
    package = ROOT / "src" / "ledgerpower"
    wanted = {p.name for p in package.glob("*.py")} - {"__init__.py"}
    assert len(wanted) > 10
    assert named == wanted
    assert "`api/`" in line.group(1) and "`tools/`" in line.group(1)
    assert "`benchmarks/planted.py`" in line.group(1)


def test_readme_names_every_checked_folder() -> None:
    readme = read(ROOT / "README.md")
    types = re.search(
        r"(?m)^\t\$\(VENV\)/bin/mypy --strict (.*)$", read(ROOT / "Makefile")
    )
    assert types is not None
    folders = ["src", "tests", "tools", "benchmarks", "scripts"]
    assert types.group(1).split() == folders
    named = "`src`, `tests`, `tools`, `benchmarks` and `scripts`"
    assert f"`mypy --strict` on {named}" in readme
    assert "for `src/ledgerpower`, `tools`, `benchmarks` and `scripts`)" in readme
    options = read(ROOT / "pyproject.toml")
    assert "--cov=ledgerpower --cov=tools --cov=benchmarks --cov=scripts " in options


def test_spec_says_which_steps_are_not_make_targets() -> None:
    spec = read(ROOT / "docs" / "spec.md")
    assert (
        "In the test job, steps call Makefile targets, apart from the checkout, "
        "setup and upload actions; the aggregator job runs one shell test."
    ) in spec


def test_notices_name_the_pages_that_hold_urls() -> None:
    notices = read(ROOT / "THIRD_PARTY_NOTICES.md")
    assert (
        "(URLs and read dates are in the spec, the ADRs, docs/local-limits.md "
        "and docs/benchmark.md)"
    ) in notices
    for name in ("spec.md", "local-limits.md", "benchmark.md"):
        assert "learn.microsoft.com/" in read(ROOT / "docs" / name), name


def test_version_matches_the_newest_changelog_heading() -> None:
    text = read(ROOT / "CHANGELOG.md")
    headings = re.findall(r"(?m)^## (.+)$", text)
    assert headings[0] == "Unreleased"
    numbered = [x for x in headings if re.fullmatch(r"\d+\.\d+\.\d+", x)]
    assert numbered
    assert numbered[0] == read(ROOT / "VERSION").strip() == ledgerpower.__version__
    assert re.search(r"(?m)^## Unreleased\n\n## ", text)
