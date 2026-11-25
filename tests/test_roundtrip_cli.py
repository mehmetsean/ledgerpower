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


def test_pack_writes_the_three_zip_entries(tmp_path: Path) -> None:
    out = tmp_path / "s.zip"
    run_pac(
        ["solution", "pack", "--zipfile", str(out), "--folder", str(SOURCE)],
        ROOT,
    )
    with zipfile.ZipFile(out) as archive:
        names = sorted(archive.namelist())
    assert names == ["[Content_Types].xml", "customizations.xml", "solution.xml"]


def test_round_trip_of_the_shipped_solution_has_no_differences(tmp_path: Path) -> None:
    assert round_trip(ROOT, SOURCE, tmp_path) == []


def test_unpack_drops_the_empty_relationships_file(tmp_path: Path) -> None:
    round_trip(ROOT, SOURCE, tmp_path)
    assert sorted(snapshot(tmp_path / "unpacked")) == [
        "Other/Customizations.xml",
        "Other/Solution.xml",
    ]
    assert "Other/Relationships.xml" in {
        p.relative_to(SOURCE).as_posix() for p in SOURCE.rglob("*.xml")
    }


def test_round_trip_sees_a_changed_source_file(tmp_path: Path) -> None:
    changed = tmp_path / "src"
    shutil.copytree(SOURCE, changed)
    path = changed / "Other" / "Solution.xml"
    path.write_text(
        path.read_text(encoding="utf-8-sig").replace(
            "<Version>1.0</Version>", "<Version>2.0</Version>"
        ),
        encoding="utf-8",
    )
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
    with pytest.raises(PacError, match=re.escape("command failed with exit code")):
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


def test_telemetry_can_be_switched_off() -> None:
    run_pac(["telemetry", "disable"], ROOT)
    assert "Telemetry is currently disabled" in run_pac(["telemetry", "status"], ROOT)
