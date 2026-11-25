import json
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LICENSE_LINE = "Copyright (c) 2026 Mehmet Tuzunkan. All rights reserved."


def test_license_file_starts_with_the_notice() -> None:
    assert (ROOT / "LICENSE").read_text(encoding="utf-8").splitlines()[
        0
    ] == LICENSE_LINE


def test_pyproject_license_fields() -> None:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project = data["project"]
    assert project["license"] == "LicenseRef-Proprietary"
    assert project["license-files"] == ["LICENSE"]
    assert not any(c.startswith("License ::") for c in project.get("classifiers", []))


def test_package_json_is_private_and_proprietary() -> None:
    data = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
    assert data["private"] is True
    assert data["license"] == "LicenseRef-Proprietary"


def test_node_version_file_meets_the_engines_range() -> None:
    data = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
    match = re.fullmatch(r">=([0-9]+)", data["engines"]["node"])
    assert match is not None
    major = int((ROOT / ".nvmrc").read_text(encoding="utf-8").strip())
    assert major >= int(match.group(1))


def test_cli_is_pinned_to_an_exact_version() -> None:
    path = ROOT / ".config" / "dotnet-tools.json"
    tools = json.loads(path.read_text(encoding="utf-8"))["tools"]
    assert list(tools) == ["microsoft.powerapps.cli.tool"]
    entry = tools["microsoft.powerapps.cli.tool"]
    assert re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", entry["version"])
    assert entry["commands"] == ["pac"]


def test_sdk_is_pinned_in_global_json() -> None:
    data = json.loads((ROOT / "global.json").read_text(encoding="utf-8"))
    assert re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", data["sdk"]["version"])


def test_solution_identity_is_the_documented_one() -> None:
    text = (ROOT / "solution" / "src" / "Other" / "Solution.xml").read_text(
        encoding="utf-8"
    )
    assert "<UniqueName>ledgerpower</UniqueName>" in text
    assert "<UniqueName>Tuzunko</UniqueName>" in text
    assert "<CustomizationPrefix>tzk</CustomizationPrefix>" in text


def test_project_file_has_no_floating_package_versions() -> None:
    text = (ROOT / "solution" / "ledgerpower.cdsproj").read_text(encoding="utf-8")
    versions = re.findall(r'<PackageReference Include="[^"]+" Version="([^"]+)"', text)
    assert len(versions) == 2
    assert all(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", v) for v in versions)
