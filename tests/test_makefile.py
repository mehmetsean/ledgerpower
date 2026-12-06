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


def node_check(tmp_path: Path, need: str) -> subprocess.CompletedProcess[str]:
    folder = tmp_path / "component"
    folder.mkdir()
    (folder / "package.json").write_text(f'{{"engines": {{"node": ">={need}"}}}}')
    args = ["make", "-f", str(ROOT / "Makefile"), "node-version"]
    return run([*args, f"NODE_DIR={folder}"], ROOT)


def test_node_version_compares_the_patch(tmp_path: Path) -> None:
    have = [int(x) for x in node_version().split(".")]
    later = f"{have[0]}.{have[1]}.{have[2] + 1}"
    done = node_check(tmp_path, later)
    assert done.returncode != 0
    assert f"{later} or later is needed" in done.stderr


def test_node_version_accepts_a_two_part_engines_value(tmp_path: Path) -> None:
    major_minor = ".".join(node_version().split(".")[:2])
    assert node_check(tmp_path, major_minor).returncode == 0


def test_node_version_refuses_a_two_part_engines_value_above_the_running_one(
    tmp_path: Path,
) -> None:
    major, minor = (int(x) for x in node_version().split(".")[:2])
    later = f"{major}.{minor + 1}"
    done = node_check(tmp_path, later)
    assert done.returncode != 0
    assert f"Node {later} or later is needed" in done.stderr


def test_node_version_accepts_the_running_version(tmp_path: Path) -> None:
    assert node_check(tmp_path, node_version()).returncode == 0


def node_version() -> str:
    done = run(["node", "-p", "process.versions.node"], ROOT)
    return done.stdout.strip()


def test_node_version_passes_here() -> None:
    assert run(["make", "node-version"], ROOT).returncode == 0


@pytest.mark.parametrize("os_name", ["Darwin", "Linux"])
def test_pack_builds_from_the_real_path(tmp_path: Path, os_name: str) -> None:
    link = tmp_path / "link"
    link.symlink_to(ROOT, target_is_directory=True)
    args = ["make", "-n", "pack", f"LP_OS={os_name}"]
    done = run(args, link, {**clean_env(), "PWD": str(link)})
    assert done.returncode == 0
    start = f'cd "{ROOT.resolve()}/solution" && '
    found = [x for x in done.stdout.splitlines() if x.endswith(" dotnet build")]
    assert len(found) == 1
    assert found[0].startswith(start)
    assert str(link) not in found[0]


def telemetry(tmp_path: Path, os_name: str) -> Path:
    home = tmp_path / "a home"
    home.mkdir()
    node = tmp_path / "component"
    args = ["make", "-f", str(ROOT / "Makefile"), "node-telemetry"]
    args += [f"LP_OS={os_name}", f"HOME={home}", f"NODE_DIR={node}"]
    assert run(args, tmp_path).returncode == 0
    return home


@pytest.mark.parametrize(
    ("os_name", "place"),
    [
        ("Linux", "component/.pcf-home/.config/Microsoft/PowerAppsCli"),
        ("Darwin", "component/~/Library/Microsoft/PowerAppsCli"),
    ],
)
def test_node_telemetry_turns_the_setting_off(
    tmp_path: Path, os_name: str, place: str
) -> None:
    home = telemetry(tmp_path, os_name)
    files = sorted(tmp_path.rglob("usersettings.json"))
    assert files == [tmp_path / place / "usersettings.json"]
    found = json.loads(files[0].read_text(encoding="utf-8"))
    assert found["telemetryEnabled"] is False
    assert list(home.iterdir()) == []


def dry_run(target: str, *extra: str, env: dict[str, str] | None = None) -> str:
    done = run(["make", "-n", target, *extra], ROOT, env)
    assert done.returncode == 0, done.stderr
    return done.stdout


def test_on_linux_the_pcf_tools_get_a_repo_home() -> None:
    home = f'HOME="{ROOT / "component" / ".pcf-home"}"'
    for target in ("pack", "node-build", "node-types"):
        found = dry_run(target, "LP_OS=Linux")
        lines = [
            x for x in found.splitlines() if " npm run " in x or "dotnet build" in x
        ]
        assert lines, target
        for line in lines:
            assert line.count(home) == max(1, line.count(" npm run ")), line
    assert "NUGET_PACKAGES=" in dry_run("pack", "LP_OS=Linux")


def test_an_environment_variable_does_not_pick_the_os_branch() -> None:
    plain = dry_run("node-build")
    assert dry_run("node-build", env={**clean_env(), "LP_OS": "Bogus"}) == plain
    assert dry_run("node-build", env={**clean_env(), "LP_OS": "Linux"}) == plain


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
