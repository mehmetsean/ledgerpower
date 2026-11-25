import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args, cwd=cwd, capture_output=True, text=True, timeout=60, check=False
    )


def make_repo(tmp_path: Path, content: bytes) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    shutil.copy(ROOT / "Makefile", repo / "Makefile")
    (repo / "file.txt").write_bytes(content)
    run(["git", "init", "-q"], repo)
    run(["git", "add", "-A"], repo)
    return repo


def test_dashes_target_passes_on_plain_text(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, b"plain text\n")
    done = run(["make", "dashes"], repo)
    assert done.returncode == 0
    assert "dash check ok" in done.stdout


def test_dashes_target_fails_on_an_em_dash(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, b"a \xe2\x80\x94 b\n")
    assert run(["make", "dashes"], repo).returncode != 0


def test_dashes_target_fails_on_an_en_dash(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, b"a \xe2\x80\x93 b\n")
    assert run(["make", "dashes"], repo).returncode != 0


def test_dashes_target_fails_on_a_dash_in_a_file_name(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, b"plain\n")
    (repo / f"a{chr(0x2014)}b.txt").write_bytes(b"plain\n")
    assert run(["make", "dashes"], repo).returncode != 0


def test_node_version_fails_when_node_is_too_old(tmp_path: Path) -> None:
    folder = tmp_path / "component"
    folder.mkdir()
    (folder / "package.json").write_text('{"engines": {"node": ">=999.0.0"}}')
    done = run(
        ["make", "-f", str(ROOT / "Makefile"), "node-version", f"NODE_DIR={folder}"],
        ROOT,
    )
    assert done.returncode != 0
    assert "999.0.0 or later is needed" in done.stderr


def test_node_version_passes_here() -> None:
    assert run(["make", "node-version"], ROOT).returncode == 0
