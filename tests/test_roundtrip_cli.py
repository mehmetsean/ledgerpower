import re
import shutil
import zipfile
from pathlib import Path

import pytest

from ledgerpower.pac import PacError, run_pac
from ledgerpower.roundtrip import compare, round_trip, snapshot
from tests.pac_support import require_dotnet

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "solution" / "src"

pytestmark = pytest.mark.xdist_group("pac")


@pytest.fixture(autouse=True)
def dotnet_ready() -> None:
    require_dotnet()


def test_pack_writes_the_expected_zip_entries(tmp_path: Path) -> None:
    out = tmp_path / "s.zip"
    run_pac(
        [
            "solution",
            "pack",
            "--zipfile",
            str(out),
            "--folder",
            str(SOURCE),
            "--packagetype",
            "Unmanaged",
        ],
        ROOT,
    )
    with zipfile.ZipFile(out) as archive:
        names = sorted(archive.namelist())
    assert names == [
        "AppModuleSiteMaps/tzk_ledgerpower/AppModuleSiteMap.xml",
        "AppModules/tzk_ledgerpower/AppModule.xml",
        "Workflows/InvoiceApproval-912307CA-68ED-5833-842F-7F72C9B39B56.json",
        "[Content_Types].xml",
        "customizations.xml",
        "environmentvariabledefinitions/tzk_approvalthresholdcents/"
        "environmentvariabledefinition.xml",
        "environmentvariabledefinitions/tzk_approveremail/"
        "environmentvariabledefinition.xml",
        "solution.xml",
    ]


def test_round_trip_of_the_shipped_solution_has_no_differences(tmp_path: Path) -> None:
    assert round_trip(ROOT, SOURCE, tmp_path) == []


def test_unpack_writes_every_source_file(tmp_path: Path) -> None:
    round_trip(ROOT, SOURCE, tmp_path)
    assert sorted(snapshot(tmp_path / "unpacked")) == [
        "AppModuleSiteMaps/tzk_ledgerpower/AppModuleSiteMap.xml",
        "AppModules/tzk_ledgerpower/AppModule.xml",
        "Entities/tzk_approval/Entity.xml",
        "Entities/tzk_invoice/Entity.xml",
        "Entities/tzk_invoice/SavedQueries/{f30a6faa-a780-5687-b383-b59ac72c732c}.xml",
        "Entities/tzk_vendor/Entity.xml",
        "Other/Customizations.xml",
        "Other/Relationships.xml",
        "Other/Relationships/tzk_invoice.xml",
        "Other/Relationships/tzk_vendor.xml",
        "Other/Solution.xml",
        "Roles/Ledgerpower Approver.xml",
        "Roles/Ledgerpower Clerk.xml",
        "Roles/Ledgerpower Reader.xml",
        "Workflows/InvoiceApproval-912307CA-68ED-5833-842F-7F72C9B39B56.json",
        "Workflows/InvoiceApproval-912307CA-68ED-5833-842F-7F72C9B39B56.json.data.xml",
        "environmentvariabledefinitions/tzk_approvalthresholdcents/"
        "environmentvariabledefinition.xml",
        "environmentvariabledefinitions/tzk_approveremail/"
        "environmentvariabledefinition.xml",
    ]


def test_round_trip_sees_a_changed_source_file(tmp_path: Path) -> None:
    changed = tmp_path / "src"
    shutil.copytree(SOURCE, changed)
    path = changed / "Other" / "Solution.xml"
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    old = f"<Version>{version}.0</Version>"
    text = path.read_text(encoding="utf-8-sig")
    assert text.count(old) == 1
    path.write_text(text.replace(old, "<Version>2.0</Version>"), encoding="utf-8")
    work = tmp_path / "work"
    work.mkdir()
    packed = tmp_path / "again.zip"
    run_pac(
        ["solution", "pack", "--zipfile", str(packed), "--folder", str(changed)],
        ROOT,
    )
    run_pac(
        ["solution", "unpack", "--zipfile", str(packed), "--folder", str(work / "u")],
        ROOT,
    )
    assert compare(SOURCE, work / "u") == ["content differs: Other/Solution.xml"]


def test_pack_of_an_empty_folder_is_a_clean_error(tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    prefix = re.escape("command failed with exit code 1: ")
    tail = re.escape("empty/Other/Customizations.xml'.")
    with pytest.raises(PacError, match=f"^{prefix}.*{tail}$"):
        run_pac(
            [
                "solution",
                "pack",
                "--zipfile",
                str(tmp_path / "x.zip"),
                "--folder",
                str(empty),
            ],
            ROOT,
        )


def test_unmanaged_pack_type_turns_managed_from_2_into_0(tmp_path: Path) -> None:
    def managed(path: Path) -> str:
        text = path.read_text(encoding="utf-8-sig")
        return text.split("<Managed>")[1].split("</Managed>")[0]

    assert managed(SOURCE / "Other" / "Solution.xml") == "2"
    round_trip(ROOT, SOURCE, tmp_path)
    assert managed(tmp_path / "unpacked" / "Other" / "Solution.xml") == "0"


def test_file_the_pack_drops_is_reported_as_missing(tmp_path: Path) -> None:
    changed = tmp_path / "src"
    shutil.copytree(SOURCE, changed)
    (changed / "Other" / "Notes.txt").write_text("note\n", encoding="utf-8")
    work = tmp_path / "work"
    work.mkdir()
    assert round_trip(ROOT, changed, work) == [
        "missing after round trip: Other/Notes.txt"
    ]


def test_compare_reports_a_file_only_in_the_unpacked_folder_as_extra(
    tmp_path: Path,
) -> None:
    changed = tmp_path / "src"
    shutil.copytree(SOURCE, changed)
    script = changed / "WebResources" / "a.js"
    script.parent.mkdir()
    script.write_text("x\n", encoding="utf-8")
    work = tmp_path / "work"
    work.mkdir()
    assert round_trip(ROOT, changed, work) == []
    script.unlink()
    assert compare(changed, work / "unpacked") == [
        "extra after round trip: WebResources/a.js"
    ]
