import os
import shutil
import subprocess
import sys
from pathlib import Path

from tools.stamp_version import PLACES, main

ROOT = Path(__file__).resolve().parent.parent
BUMPED = "9876.5.4"
RUN = ["tests/test_stamp_version.py", "tests/test_zipcheck.py"]


def test_the_version_tests_pass_after_a_bump(tmp_path: Path) -> None:
    skip = shutil.ignore_patterns("__pycache__", ".hypothesis")
    for name in ("src", "tests", "tools", "solution/src", "docs"):
        shutil.copytree(ROOT / name, tmp_path / name, ignore=skip)
    named = ["README.md", "CHANGELOG.md", "pyproject.toml"]
    named += ["connector/apiDefinition.swagger.json"]
    named += ["component/AgingBuckets/ControlManifest.Input.xml"]
    for name in [*named, *(place[0] for place in PLACES)]:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / name, tmp_path / name)
    (tmp_path / "VERSION").write_text(f"{BUMPED}\n", encoding="utf-8")
    assert main(["--write"], tmp_path) == 0
    path = os.pathsep.join([str(tmp_path / "src"), str(tmp_path)])
    command = [sys.executable, "-m", "pytest", "-q", "-o", "addopts="]
    done = subprocess.run(
        [*command, "-p", "no:cacheprovider", *RUN],
        cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": path},
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert done.returncode == 0, done.stdout[-3000:]
