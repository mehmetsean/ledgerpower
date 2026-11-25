import importlib.metadata
import json
import os
import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
COMMIT = re.compile(r"\b[0-9a-f]{40}\b")


def read(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def pyproject_pin() -> str:
    data = tomllib.loads(read("pyproject.toml"))
    pins = data["project"]["optional-dependencies"]["data"]
    assert len(pins) == 1
    assert pins[0].startswith("synthbiz @ git+https://github.com/mehmetsean/synthbiz@")
    commit: str = pins[0].rsplit("@", 1)[1]
    return commit


def test_the_pin_is_one_full_commit_in_every_file() -> None:
    commit = pyproject_pin()
    assert COMMIT.fullmatch(commit)
    assert set(COMMIT.findall(read("DATA.md"))) == {commit}
    make = re.findall(r"(?m)^SYNTHBIZ := .*@([0-9a-f]{40})$", read("Makefile"))
    assert make == [commit]
    assert "tag v0.3.0" in read("DATA.md")


def test_installed_synthbiz_is_the_pinned_commit() -> None:
    try:
        dist = importlib.metadata.distribution("synthbiz")
    except importlib.metadata.PackageNotFoundError:
        if os.environ.get("CI") == "true":
            pytest.fail("synthbiz is missing and CI is true")
        pytest.skip("synthbiz is missing")
    raw = dist.read_text("direct_url.json")
    assert raw is not None
    assert json.loads(raw)["vcs_info"]["commit_id"] == pyproject_pin()
    assert dist.version == "0.3.0"


def test_data_md_names_every_script_and_test_it_mentions() -> None:
    text = read("DATA.md")
    found = 0
    for token in re.findall(r"`((?:tools|tests|src)/[^`\s]+)`", text):
        found += 1
        assert (ROOT / token).is_file(), token
    assert found >= 5
