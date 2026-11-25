import json
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LICENSE_LINE = "Copyright (c) 2026 Mehmet Tuzunkan. All rights reserved."


def test_license_is_the_template_with_the_year() -> None:
    template = (ROOT / "tests" / "fixtures" / "license_template.txt").read_text(
        encoding="utf-8"
    )
    expected = template.replace("YEAR", "2026")
    assert (ROOT / "LICENSE").read_text(encoding="utf-8") == expected
    assert expected.splitlines()[0] == LICENSE_LINE


def test_pyproject_license_fields() -> None:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project = data["project"]
    assert project["license"] == "LicenseRef-Proprietary"
    assert project["license-files"] == ["LICENSE"]
    assert not any(c.startswith("License ::") for c in project.get("classifiers", []))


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
    assert data["sdk"]["rollForward"] == "latestPatch"


def test_nuget_sources_are_cleared_and_only_nuget_org_is_mapped() -> None:
    text = (ROOT / "NuGet.config").read_text(encoding="utf-8")
    assert "<clear />" in text
    assert re.findall(r'<add key="([^"]+)"', text) == ["nuget.org"]
    assert "<packageSourceMapping>" in text


def test_workflow_actions_are_pinned_to_full_hashes() -> None:
    text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    uses = re.findall(r"uses: (\S+)", text)
    assert len(uses) == 4
    assert all(re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", u) for u in uses)
    assert "cancel-in-progress: ${{ github.event_name == 'pull_request' }}" in text


def test_python_install_uses_hashes() -> None:
    make = (ROOT / "Makefile").read_text(encoding="utf-8")
    assert "--require-hashes -r requirements-dev.txt" in make
    text = (ROOT / "requirements-dev.txt").read_text(encoding="utf-8")
    blocks = re.findall(
        r"(?m)^([A-Za-z0-9_.-]+)==(\S+) \\\n((?:    --hash=.*\n?)+)", text
    )
    pins = re.findall(r"(?m)^[A-Za-z0-9_.-]+==\S+", text)
    assert len(blocks) == len(pins) > 10
    assert all("--hash=sha256:" in b[2] for b in blocks)
    names = {b[0].lower(): b[1] for b in blocks}
    build = (ROOT / "requirements-build.in").read_text(encoding="utf-8")
    for line in build.split():
        name, _, version = line.partition("==")
        assert name.lower() in names
        if version:
            assert names[name.lower()] == version
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    runtime = project["project"]["dependencies"]
    assert runtime == ["jsonschema==4.26.0"]
    for dep in runtime + project["project"]["optional-dependencies"]["dev"]:
        name, _, version = dep.partition("==")
        assert names[name.lower()] == version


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


def test_npm_packages_are_exact_and_installed_from_the_lock() -> None:
    package = json.loads((ROOT / "component" / "package.json").read_text("utf-8"))
    versions = package["devDependencies"]
    assert len(versions) > 10
    assert all(re.fullmatch(r"\d+\.\d+\.\d+", v) for v in versions.values())
    assert package["private"] is True
    assert package["license"] == "LicenseRef-Proprietary"
    engines = package["engines"]["node"].removeprefix(">=")
    assert (ROOT / ".nvmrc").read_text("utf-8").strip() == engines
    assert (ROOT / "component" / "package-lock.json").is_file()
    make = (ROOT / "Makefile").read_text(encoding="utf-8")
    assert "npm ci --ignore-scripts" in make
    assert "PP_TOOLS_TELEMETRY_OPTOUT := 1" in make


def test_nuget_package_references_are_exact() -> None:
    projects = sorted(ROOT.glob("**/*.pcfproj")) + sorted(ROOT.glob("**/*.cdsproj"))
    assert len(projects) >= 2
    for project in projects:
        if "node_modules" in project.parts:
            continue
        text = project.read_text(encoding="utf-8")
        versions = re.findall(r'<PackageReference [^>]*Version="([^"]+)"', text)
        assert versions, project.name
        assert all(re.fullmatch(r"\d+(\.\d+){2,3}", v) for v in versions), project.name
