import tempfile
import zipfile
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ledgerpower.zipcheck import MAX_ENTRY_BYTES, check_zip, main
from tests.solution_support import ROOT, SOURCE

MANIFEST = ROOT / "component" / "AgingBuckets" / "ControlManifest.Input.xml"
CONTROL = "tzk_Tzk.AgingBuckets"
ROLES = ["Ledgerpower Approver", "Ledgerpower Clerk", "Ledgerpower Reader"]
TABLES = ["tzk_approval", "tzk_invoice", "tzk_vendor"]


def customizations(
    tables: list[str] = TABLES,
    roles: list[str] = ROLES,
    controls: list[str] | None = None,
) -> str:
    controls = [CONTROL] if controls is None else controls
    rows = "".join(f"<Entity><Name>{t}</Name></Entity>" for t in tables)
    people = "".join(f'<Role name="{r}" />' for r in roles)
    parts = "".join(
        f"<CustomControl><Name>{c}</Name></CustomControl>" for c in controls
    )
    return (
        f"<ImportExportXml><Entities>{rows}</Entities><Roles>{people}</Roles>"
        f"<CustomControls>{parts}</CustomControls></ImportExportXml>"
    )


def solution(root_type: str = "66", name: str = CONTROL) -> str:
    item = f'<RootComponent type="{root_type}" schemaName="{name}" />'
    return (
        "<ImportExportXml><SolutionManifest><RootComponents>"
        f"{item}</RootComponents></SolutionManifest></ImportExportXml>"
    )


def make_zip(path: Path, skip: str = "", **parts: str) -> Path:
    entries = {
        "customizations.xml": customizations(),
        "solution.xml": solution(),
        f"Controls/{CONTROL}/ControlManifest.xml": "<manifest />",
        f"Controls/{CONTROL}/bundle.js": "x",
    }
    entries.update(parts)
    with zipfile.ZipFile(path, "w") as archive:
        for name, text in entries.items():
            if name != skip:
                archive.writestr(name, text)
    return path


def run(path: Path) -> list[str]:
    return check_zip(path, SOURCE, MANIFEST)


def test_a_zip_with_everything_passes(tmp_path: Path) -> None:
    assert run(make_zip(tmp_path / "a.zip")) == []


def test_source_has_three_tables_and_three_roles() -> None:
    assert len(list((SOURCE / "Entities").glob("*/Entity.xml"))) == 3
    assert len(list((SOURCE / "Roles").glob("*.xml"))) == 3


def test_missing_table_is_found(tmp_path: Path) -> None:
    path = make_zip(
        tmp_path / "a.zip", **{"customizations.xml": customizations(TABLES[:2])}
    )
    assert run(path) == ["tables in the zip differ from the source"]


def test_missing_role_is_found(tmp_path: Path) -> None:
    path = make_zip(
        tmp_path / "a.zip", **{"customizations.xml": customizations(roles=ROLES[:2])}
    )
    assert run(path) == ["roles in the zip differ from the source"]


def test_component_missing_from_customizations_is_found(tmp_path: Path) -> None:
    path = make_zip(
        tmp_path / "a.zip", **{"customizations.xml": customizations(controls=[])}
    )
    assert run(path) == ["the component is not listed in customizations.xml"]


def test_component_missing_as_root_is_found(tmp_path: Path) -> None:
    path = make_zip(tmp_path / "a.zip", **{"solution.xml": solution("1")})
    assert run(path) == ["the component is not a root component"]


@pytest.mark.parametrize("name", ["ControlManifest.xml", "bundle.js"])
def test_component_file_missing_is_found(tmp_path: Path, name: str) -> None:
    entry = f"Controls/{CONTROL}/{name}"
    path = make_zip(tmp_path / "a.zip", skip=entry)
    assert run(path) == [f"entry {entry} is missing"]


def test_missing_customizations_is_found(tmp_path: Path) -> None:
    path = make_zip(tmp_path / "a.zip", skip="customizations.xml")
    assert run(path) == ["entry customizations.xml is missing"]


def test_broken_xml_is_found(tmp_path: Path) -> None:
    path = make_zip(tmp_path / "a.zip", **{"solution.xml": "<a"})
    assert run(path) == ["entry solution.xml is not well formed XML"]


def test_document_type_is_refused(tmp_path: Path) -> None:
    text = '<!DOCTYPE a [<!ENTITY x "y">]><a>&x;</a>'
    path = make_zip(tmp_path / "a.zip", **{"solution.xml": text})
    assert run(path) == ["entry solution.xml has a document type"]


def test_entry_size_edge(tmp_path: Path) -> None:
    pad = " " * (MAX_ENTRY_BYTES - len(solution()))
    path = make_zip(tmp_path / "a.zip", **{"solution.xml": solution() + pad})
    assert run(path) == []
    path = make_zip(tmp_path / "b.zip", **{"solution.xml": solution() + pad + " "})
    message = f"entry solution.xml is larger than {MAX_ENTRY_BYTES} bytes"
    assert run(path) == [message]


def test_not_a_zip_and_missing_file(tmp_path: Path) -> None:
    (tmp_path / "x.zip").write_text("plain", encoding="utf-8")
    assert run(tmp_path / "x.zip") == ["the file is not a readable zip"]
    assert run(tmp_path / "none.zip") == ["the file is not a readable zip"]


def test_bad_manifest_is_reported(tmp_path: Path) -> None:
    path = make_zip(tmp_path / "a.zip")
    bad = tmp_path / "m.xml"
    bad.write_text("<manifest />", encoding="utf-8")
    assert check_zip(path, SOURCE, bad) == ["the component manifest has no control"]
    bad.write_text("<a", encoding="utf-8")
    assert check_zip(path, SOURCE, bad) == ["the component manifest cannot be read"]
    assert check_zip(path, SOURCE, tmp_path / "none.xml") == [
        "the component manifest cannot be read"
    ]


def test_unreadable_source_role_is_reported(tmp_path: Path) -> None:
    source = tmp_path / "src"
    (source / "Roles").mkdir(parents=True)
    (source / "Roles" / "a.xml").write_text("<a", encoding="utf-8")
    path = make_zip(tmp_path / "a.zip")
    result = check_zip(path, source, MANIFEST)
    assert result[-1] == "a role file in the source cannot be read"


def test_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = make_zip(tmp_path / "a.zip")
    assert main([str(path), str(SOURCE), str(MANIFEST)]) == 0
    assert capsys.readouterr().out == "zip check ok\n"
    path = make_zip(tmp_path / "b.zip", skip="solution.xml")
    assert main([str(path), str(SOURCE), str(MANIFEST)]) == 1
    assert capsys.readouterr().out == "entry solution.xml is missing\n"
    assert main([]) == 2
    assert "usage" in capsys.readouterr().out


@given(st.binary(max_size=200), st.binary(max_size=200))
def test_random_bytes_in_entries_never_raise(
    solution_data: bytes, custom: bytes
) -> None:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "a.zip"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("solution.xml", solution_data)
            archive.writestr("customizations.xml", custom)
        result = run(path)
    assert result
    assert all(isinstance(line, str) for line in result)
