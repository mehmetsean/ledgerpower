import json
import os
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from tests.pac_support import require_dotnet

ROOT = Path(__file__).resolve().parent.parent


def clean_env() -> dict[str, str]:
    drop = ("MAKEFLAGS", "MFLAGS", "MAKELEVEL")
    return {k: v for k, v in os.environ.items() if k not in drop}


def run(
    args: list[str], cwd: Path, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=cwd,
        env=clean_env() if env is None else env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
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


def test_pack_builds_from_the_real_path(tmp_path: Path) -> None:
    link = tmp_path / "link"
    link.symlink_to(ROOT, target_is_directory=True)
    done = run(["make", "-n", "pack"], link, {**clean_env(), "PWD": str(link)})
    assert done.returncode == 0
    assert f'cd "{ROOT.resolve()}/solution" && dotnet build' in done.stdout


def telemetry(tmp_path: Path, os_name: str) -> Path:
    home = tmp_path / "a home"
    node = tmp_path / "component"
    args = ["make", "-f", str(ROOT / "Makefile"), "node-telemetry"]
    args += [f"OS_NAME={os_name}", f"HOME={home}", f"NODE_DIR={node}"]
    assert run(args, tmp_path).returncode == 0
    return home


@pytest.mark.parametrize(
    ("os_name", "place"),
    [
        ("Linux", "a home/.config/Microsoft/PowerAppsCli"),
        ("Darwin", "component/~/Library/Microsoft/PowerAppsCli"),
    ],
)
def test_node_telemetry_turns_the_setting_off(
    tmp_path: Path, os_name: str, place: str
) -> None:
    telemetry(tmp_path, os_name)
    files = sorted(tmp_path.rglob("usersettings.json"))
    assert files == [tmp_path / place / "usersettings.json"]
    found = json.loads(files[0].read_text(encoding="utf-8"))
    assert found["telemetryEnabled"] is False


def test_the_component_build_runs_no_npm_install() -> None:
    tree = ET.parse(ROOT / "component" / "component.pcfproj")
    space = {"m": "http://schemas.microsoft.com/developer/msbuild/2003"}
    found = [x.text for x in tree.iterfind(".//m:PcfEnableAutoNpmInstall", space)]
    assert found == ["false"]
    assert tree.find(".//m:PcfAlwaysNpmInstall", space) is None


def test_the_evaluated_project_turns_npm_install_off() -> None:
    require_dotnet()
    args = ["dotnet", "msbuild", "component/component.pcfproj"]
    args += ["-getProperty:PcfEnableAutoNpmInstall"]
    done = run(args, ROOT)
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout.strip() == "false"
