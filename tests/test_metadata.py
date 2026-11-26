import json
import re
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
LICENSE_LINE = "Copyright (c) 2026 Mehmet Tuzunkan. All rights reserved."


UPLOAD = (
    "!github.event.repository.private && github.event_name == 'push' "
    "&& github.ref == 'refs/heads/main'"
)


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
    assert len(uses) == 5
    assert all(re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", u) for u in uses)
    assert "cancel-in-progress: ${{ github.event_name == 'pull_request' }}" in text


def test_the_zip_is_uploaded_only_when_the_repo_is_not_private() -> None:
    text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    steps = [s for s in re.split(r"(?m)^      - ", text) if "upload-artifact@" in s]
    assert len(steps) == 1
    first = steps[0].splitlines()[0]
    assert first == f"if: ${{{{ {UPLOAD} }}}}"
    assert "          path: solution/bin/Debug/ledgerpower.zip\n" in steps[0]
    assert "          if-no-files-found: error\n" in steps[0]
    job = text.split("\n  ci:\n")[0]
    last = re.split(r"(?m)^      - ", job)[-1]
    assert "upload-artifact@" in last
    assert job.index("run: make readme") < job.index("upload-artifact@")


def test_every_setup_or_upload_action_skips_a_private_repo() -> None:
    text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    steps = [s for s in re.split(r"(?m)^      - ", text) if "uses: " in s]
    others = [s for s in steps if "actions/checkout@" not in s]
    assert len(others) == 4
    setup = "if: ${{ !github.event.repository.private }}\n"
    assert [s.startswith(setup) for s in others] == [True, True, True, False]
    assert others[3].startswith(f"if: ${{{{ {UPLOAD} }}}}\n")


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
    projects = [
        path
        for kind in ("pcfproj", "cdsproj", "csproj")
        for path in sorted(ROOT.glob(f"**/*.{kind}"))
        if "node_modules" not in path.parts
    ]
    assert {p.suffix for p in projects} == {".pcfproj", ".cdsproj", ".csproj"}
    for project in projects:
        text = project.read_text(encoding="utf-8")
        versions = re.findall(r'<PackageReference [^>]*Version="([^"]+)"', text)
        assert versions, project.name
        assert all(re.fullmatch(r"\d+(\.\d+){2,3}", v) for v in versions), project.name


def fx_lock() -> dict[str, str]:
    path = ROOT / "powerfx" / "LedgerPower.Fx.Tests" / "packages.lock.json"
    frameworks = json.loads(path.read_text("utf-8"))["dependencies"]
    assert list(frameworks) == ["net11.0"]
    return {name: entry["resolved"] for name, entry in frameworks["net11.0"].items()}


def test_fx_packages_are_locked_and_restored_locked() -> None:
    project = (
        ROOT / "powerfx/LedgerPower.Fx.Tests/LedgerPower.Fx.Tests.csproj"
    ).read_text("utf-8")
    pins = dict(
        re.findall(r'<PackageReference Include="([^"]+)" Version="([^"]+)"', project)
    )
    lock = fx_lock()
    assert pins["Microsoft.PowerFx.Interpreter"] == "1.8.1"
    assert all(lock[name] == version for name, version in pins.items())
    assert "<Nullable>enable</Nullable>" in project
    make = (ROOT / "Makefile").read_text("utf-8")
    assert "dotnet restore $(FX_DIR) --locked-mode" in make
    assert "dotnet test $(FX_DIR) -m:2 --no-restore" in make
    runner = ROOT / "powerfx/LedgerPower.Fx.Tests/xunit.runner.json"
    assert json.loads(runner.read_text("utf-8"))["maxParallelThreads"] == 2


def test_every_fx_package_is_mapped_to_nuget_org() -> None:
    text = (ROOT / "NuGet.config").read_text(encoding="utf-8")
    patterns = re.findall(r'<package pattern="([^"]+)"', text)
    assert "*" not in patterns
    for name in fx_lock():
        assert any(
            name == p or (p.endswith("*") and name.startswith(p[:-1])) for p in patterns
        ), name


def test_notices_name_every_fx_package_and_version() -> None:
    notices = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    listed = dict(re.findall(r"(?m)^- ([A-Za-z0-9.-]+) ([0-9.]+): ", notices))
    lock = fx_lock()
    assert len(lock) > 5
    assert {name: listed.get(name) for name in lock} == lock


def test_notices_name_every_action_of_the_workflow() -> None:
    text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    used = re.findall(r"uses: ([\w./-]+)@[0-9a-f]{40} # v([0-9.]+)", text)
    assert len(used) == len(re.findall("uses: ", text)) == 5
    notices = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    for name, version in used:
        assert f"\n- {name} {version}: MIT\n" in notices, name


def git(*args: str) -> str:
    command = ["git", "-c", "core.excludesFile=/dev/null", *args]
    done = subprocess.run(
        command, cwd=ROOT, capture_output=True, text=True, timeout=60, check=False
    )
    assert done.returncode in (0, 1), done.stderr
    return done.stdout


@pytest.mark.parametrize(
    "name",
    [
        "settings.json",
        "connector/settings.json",
        "deployment-settings.json",
        "deployment-settings.filled.json",
        "my-settings-prod.json",
        "solution/prod.settings.json",
        "solution/src/deployment-settings.json",
        "solution/Settings.json",
        "proof/DeploymentSettings.json",
        "settings.prod.json",
        "prod_settings.json",
        "deployment_settings_prod.json",
        "deploymentSettings-test.json",
        "solution/src/.DS_Store",
    ],
)
def test_a_filled_settings_copy_is_ignored(name: str) -> None:
    assert git("check-ignore", "--no-index", name) == f"{name}\n"


@pytest.mark.parametrize(
    "name",
    [
        "src/ledgerpower/schemas/settings_schema.json",
        "src/ledgerpower/settings_schema.json",
        "src/ledgerpower/usersettingsmap.json",
        "powerfx/launchSettings.json",
        "src/ledgerpower/settings.py",
    ],
)
def test_an_unrelated_file_is_not_ignored(name: str) -> None:
    assert git("check-ignore", "--no-index", name) == ""


@pytest.mark.parametrize(
    "name", ["settings_prod.json", "devsettings.json", "prodSettings.json"]
)
def test_a_name_with_no_clean_pattern_is_not_ignored(name: str) -> None:
    assert git("check-ignore", "--no-index", name) == ""


def test_no_tracked_file_is_ignored() -> None:
    kept = "solution/deployment-settings.json"
    assert git("check-ignore", "--no-index", kept) == ""
    assert kept in git("ls-files").splitlines()
    assert git("ls-files", "-ci", "--exclude-standard") == ""
