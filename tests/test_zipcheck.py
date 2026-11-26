import io
import shutil
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from ledgerpower.notice import NOTICE
from ledgerpower.zipcheck import MAX_ENTRY_BYTES, check_zip, main
from tests.solution_support import ROOT, SOURCE

MANIFEST = ROOT / "component" / "AgingBuckets" / "ControlManifest.Input.xml"
CONTROL = "tzk_Tzk.AgingBuckets"
ROLES = ["Ledgerpower Approver", "Ledgerpower Clerk", "Ledgerpower Reader"]
TABLES = ["tzk_approval", "tzk_invoice", "tzk_vendor"]
APP_ID = "{dfa4f00c-3c7e-5d9b-ac99-829b3953033b}"
APP_FILE = "AppModules/tzk_ledgerpower/AppModule.xml"
MAP_FILE = "AppModuleSiteMaps/tzk_ledgerpower/AppModuleSiteMap.xml"
FLOW_ENTRY = "Workflows/InvoiceApproval-912307CA-68ED-5833-842F-7F72C9B39B56.json"
FLOW_ID = "{912307ca-68ed-5833-842f-7f72c9b39b56}"
VERSION_FILE = ROOT / "VERSION"
CONTROL_VERSION = VERSION_FILE.read_text(encoding="utf-8").strip()
VERSION = f"{CONTROL_VERSION}.0"
OTHER_VERSION = "0.0.2" if CONTROL_VERSION == "0.0.1" else "0.0.1"
ARGS = [str(SOURCE), str(MANIFEST), str(VERSION_FILE)]
BUILT_MANIFEST = f'<manifest><control version="{CONTROL_VERSION}" /></manifest>'
VARIABLES = ["tzk_approvalthresholdcents", "tzk_approveremail"]
REFERENCES = ["tzk_ledgerpower_approvals", "tzk_ledgerpower_dataverse"]


def variable_entry(name: str) -> str:
    return f"environmentvariabledefinitions/{name}/environmentvariabledefinition.xml"


def customizations(
    tables: list[str] = TABLES,
    roles: list[str] = ROLES,
    controls: list[str] | None = None,
    flows: tuple[str, ...] = (f"/{FLOW_ENTRY}",),
    references: list[str] = REFERENCES,
) -> str:
    controls = [CONTROL] if controls is None else controls
    rows = "".join(f"<Entity><Name>{t}</Name></Entity>" for t in tables)
    people = "".join(f'<Role name="{r}" />' for r in roles)
    parts = "".join(
        f"<CustomControl><Name>{c}</Name></CustomControl>" for c in controls
    )
    work = "".join(
        f"<Workflow><JsonFileName>{f}</JsonFileName></Workflow>" for f in flows
    )
    links = "".join(
        f'<connectionreference connectionreferencelogicalname="{n}" />'
        for n in references
    )
    return (
        f"<ImportExportXml><Entities>{rows}</Entities><Roles>{people}</Roles>"
        f"<Workflows>{work}</Workflows>"
        f"<CustomControls>{parts}</CustomControls>"
        f"<connectionreferences>{links}</connectionreferences></ImportExportXml>"
    )


def solution(
    root_type: str = "66",
    name: str = CONTROL,
    app_id: str = APP_ID,
    site_map: str = "tzk_ledgerpower",
    flow_id: str = FLOW_ID,
    variables: list[str] = VARIABLES,
    version: str = VERSION,
    notes: tuple[str, ...] = (NOTICE,),
) -> str:
    item = f'<RootComponent type="{root_type}" schemaName="{name}" />'
    if site_map:
        item += f'<RootComponent type="62" schemaName="{site_map}" />'
    if app_id:
        item += f'<RootComponent type="80" id="{app_id}" />'
    if flow_id:
        item += f'<RootComponent type="29" id="{flow_id}" />'
    for variable in variables:
        item += f'<RootComponent type="380" schemaName="{variable}" />'
    texts = "".join(f'<Description description="{n}" />' for n in notes)
    return (
        f"<ImportExportXml><SolutionManifest><Version>{version}</Version>"
        f"<Descriptions>{texts}</Descriptions><RootComponents>"
        f"{item}</RootComponents></SolutionManifest></ImportExportXml>"
    )


def make_zip(path: Path, skip: str = "", extra: str = "", **parts: str | bytes) -> Path:
    entries: dict[str, str | bytes] = {
        "customizations.xml": customizations(),
        "solution.xml": solution(),
        f"Controls/{CONTROL}/ControlManifest.xml": BUILT_MANIFEST,
        f"Controls/{CONTROL}/bundle.js": "x",
        APP_FILE: "<AppModule />",
        MAP_FILE: "<AppModuleSiteMap />",
        FLOW_ENTRY: (SOURCE / FLOW_ENTRY).read_bytes(),
    }
    for variable in VARIABLES:
        entries[variable_entry(variable)] = "<environmentvariabledefinition />"
    entries.update(parts)
    with zipfile.ZipFile(path, "w") as archive:
        for name, text in entries.items():
            if name != skip:
                archive.writestr(name, text)
        if extra:
            archive.writestr(extra, entries[extra])
    return path


def run(path: Path) -> list[str]:
    return check_zip(path, SOURCE, MANIFEST, VERSION_FILE)


def test_a_zip_with_everything_passes(tmp_path: Path) -> None:
    assert run(make_zip(tmp_path / "a.zip")) == []


@pytest.mark.parametrize(
    ("part", "text", "problem"),
    [
        (
            "solution.xml",
            solution(version="1.0"),
            "the solution version in the zip differs from VERSION",
        ),
        (
            "solution.xml",
            solution(version=CONTROL_VERSION),
            "the solution version in the zip differs from VERSION",
        ),
        (
            "solution.xml",
            solution(notes=()),
            "the solution description in the zip is not the license notice",
        ),
        (
            "solution.xml",
            solution(notes=("All rights reserved.",)),
            "the solution description in the zip is not the license notice",
        ),
        (
            "solution.xml",
            solution(notes=(NOTICE, NOTICE)),
            "the solution description in the zip is not the license notice",
        ),
        (
            f"Controls/{CONTROL}/ControlManifest.xml",
            f'<manifest><control version="{OTHER_VERSION}" /></manifest>',
            "the component version in the zip differs from VERSION",
        ),
        (
            f"Controls/{CONTROL}/ControlManifest.xml",
            "<manifest />",
            "the component version in the zip differs from VERSION",
        ),
    ],
)
def test_another_version_or_description_is_found(
    tmp_path: Path, part: str, text: str, problem: str
) -> None:
    assert run(make_zip(tmp_path / "a.zip", **{part: text})) == [problem]


def test_a_zip_equal_to_the_source_but_not_to_version_is_found(tmp_path: Path) -> None:
    other = tmp_path / "VERSION"
    other.write_text(f"{OTHER_VERSION}\n", encoding="utf-8")
    path = make_zip(tmp_path / "a.zip")
    assert check_zip(path, SOURCE, MANIFEST, other) == [
        "the solution version in the zip differs from VERSION",
        "the component version in the zip differs from VERSION",
    ]


def test_a_source_notice_that_changed_with_the_zip_is_found(tmp_path: Path) -> None:
    source = tmp_path / "src"
    shutil.copytree(SOURCE, source)
    path = source / "Other" / "Solution.xml"
    text = path.read_text(encoding="utf-8")
    assert text.count(NOTICE) == 1
    path.write_text(text.replace(NOTICE, "Free."), encoding="utf-8")
    parts = {"solution.xml": solution(notes=("Free.",))}
    packed = make_zip(tmp_path / "a.zip", **parts)
    assert check_zip(packed, source, MANIFEST, VERSION_FILE) == [
        "the solution description in the zip is not the license notice"
    ]


@pytest.mark.parametrize(
    ("data", "problem"),
    [
        (None, "the VERSION file cannot be read"),
        (b"\xff", "the VERSION file cannot be read"),
        (b"", "the VERSION file holds no version"),
        (b"0.1\n", "the VERSION file holds no version"),
        (b"0.1.0\n\n", "the VERSION file holds no version"),
    ],
)
def test_a_bad_version_file_is_reported(
    tmp_path: Path, data: bytes | None, problem: str
) -> None:
    other = tmp_path / "VERSION"
    if data is not None:
        other.write_bytes(data)
    path = make_zip(tmp_path / "a.zip")
    assert check_zip(path, SOURCE, MANIFEST, other) == [problem]


def test_source_solution_carries_the_full_notice() -> None:
    root = ET.parse(SOURCE / "Other" / "Solution.xml").getroot()
    found = root.findall("SolutionManifest/Descriptions/Description")
    assert [d.get("description") for d in found] == [NOTICE]
    assert NOTICE in (ROOT / "README.md").read_text(encoding="utf-8")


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


@pytest.mark.parametrize("entry", [APP_FILE, MAP_FILE])
def test_app_file_missing_is_found(tmp_path: Path, entry: str) -> None:
    path = make_zip(tmp_path / "a.zip", skip=entry)
    assert run(path) == [f"entry {entry} is missing"]


@pytest.mark.parametrize("app_id", ["", "{00000000-0000-0000-0000-000000000000}"])
def test_app_root_component_must_match_the_source(tmp_path: Path, app_id: str) -> None:
    path = make_zip(tmp_path / "a.zip", **{"solution.xml": solution(app_id=app_id)})
    assert run(path) == ["the app modules are not the root components of the zip"]


@pytest.mark.parametrize("entry", [FLOW_ENTRY, *map(variable_entry, VARIABLES)])
def test_flow_or_variable_file_missing_is_found(tmp_path: Path, entry: str) -> None:
    path = make_zip(tmp_path / "a.zip", skip=entry)
    assert run(path) == [f"entry {entry} is missing"]


def test_changed_flow_file_is_found(tmp_path: Path) -> None:
    body = (SOURCE / FLOW_ENTRY).read_bytes() + b" "
    path = make_zip(tmp_path / "a.zip", **{FLOW_ENTRY: body.decode("utf-8")})
    assert run(path) == [f"entry {FLOW_ENTRY} differs from the source"]


def test_variable_file_with_another_root_is_found(tmp_path: Path) -> None:
    entry = variable_entry(VARIABLES[0])
    path = make_zip(tmp_path / "a.zip", **{entry: "<other />"})
    assert run(path) == [f"entry {entry} has no environmentvariabledefinition root"]


@pytest.mark.parametrize(
    ("part", "text", "problem"),
    [
        (
            "customizations.xml",
            customizations(flows=()),
            "the flows in the zip differ from the source",
        ),
        (
            "customizations.xml",
            customizations(references=REFERENCES[:1]),
            "the connection references in the zip differ from the source",
        ),
        (
            "solution.xml",
            solution(flow_id=""),
            "the flows are not the root components of the zip",
        ),
        (
            "solution.xml",
            solution(variables=VARIABLES[:1]),
            "the variables are not the root components of the zip",
        ),
    ],
)
def test_flow_parts_must_match_the_source(
    tmp_path: Path, part: str, text: str, problem: str
) -> None:
    path = make_zip(tmp_path / "a.zip", **{part: text})
    assert run(path) == [problem]


def test_bad_crc_in_an_entry_is_a_clean_problem(tmp_path: Path) -> None:
    path = tmp_path / "a.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as archive:
        archive.writestr(
            "customizations.xml", "<ImportExportXml>ZZZZ</ImportExportXml>"
        )
    data = bytearray(path.read_bytes())
    data[data.index(b"ZZZZ")] = ord("Y")
    path.write_bytes(bytes(data))
    assert run(path) == ["entry customizations.xml cannot be read"]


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


@pytest.mark.parametrize("codec", ["utf-16-le", "utf-16-be", "utf-32"])
def test_utf16_without_a_mark_is_refused(tmp_path: Path, codec: str) -> None:
    text = '<!DOCTYPE a [<!ENTITY x "y">]><a>&x;</a>'
    parts: dict[str, Any] = {"solution.xml": text.encode(codec)}
    path = make_zip(tmp_path / "a.zip", **parts)
    assert run(path) == ["entry solution.xml is not UTF-8 text"]


def test_utf16_with_a_mark_says_not_utf8(tmp_path: Path) -> None:
    text = '<!DOCTYPE a [<!ENTITY x "y">]><a>&x;</a>'
    parts: dict[str, Any] = {"solution.xml": text.encode("utf-16")}
    path = make_zip(tmp_path / "a.zip", **parts)
    assert run(path) == ["entry solution.xml is not UTF-8 text"]


def test_utf8_mark_in_an_entry_is_accepted(tmp_path: Path) -> None:
    mark = b"\xef\xbb\xbf"
    parts: dict[str, Any] = {
        "customizations.xml": mark + customizations().encode(),
        "solution.xml": mark + solution().encode(),
    }
    path = make_zip(tmp_path / "m.zip", **parts)
    assert run(path) == []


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
    assert check_zip(path, SOURCE, bad, VERSION_FILE) == [
        "the component manifest has no control"
    ]
    bad.write_text("<a", encoding="utf-8")
    assert check_zip(path, SOURCE, bad, VERSION_FILE) == [
        "the component manifest cannot be read"
    ]
    assert check_zip(path, SOURCE, tmp_path / "none.xml", VERSION_FILE) == [
        "the component manifest cannot be read"
    ]


def test_unreadable_source_role_is_reported(tmp_path: Path) -> None:
    source = tmp_path / "src"
    (source / "Roles").mkdir(parents=True)
    (source / "Roles" / "a.xml").write_text("<a", encoding="utf-8")
    path = make_zip(tmp_path / "a.zip")
    result = check_zip(path, source, MANIFEST, VERSION_FILE)
    assert result[-1] == "a role file in the source cannot be read"


def test_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = make_zip(tmp_path / "a.zip")
    assert main([str(path), *ARGS]) == 0
    assert capsys.readouterr().out == "zip check ok\n"
    path = make_zip(tmp_path / "b.zip", skip="solution.xml")
    assert main([str(path), *ARGS]) == 1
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


def test_source_file_with_a_document_type_is_refused(tmp_path: Path) -> None:
    source = tmp_path / "src"
    (source / "Roles").mkdir(parents=True)
    text = '<!DOCTYPE a [<!ENTITY x "y">]><Role name="r" />'
    (source / "Roles" / "a.xml").write_text(text, encoding="utf-8")
    result = check_zip(make_zip(tmp_path / "a.zip"), source, MANIFEST, VERSION_FILE)
    assert result[-1] == "a role file in the source has a document type"


def test_source_file_in_utf16_is_refused(tmp_path: Path) -> None:
    source = tmp_path / "src"
    (source / "Roles").mkdir(parents=True)
    text = '<!DOCTYPE a [<!ENTITY x "y">]><Role name="r" />'
    (source / "Roles" / "a.xml").write_bytes(text.encode("utf-16"))
    result = check_zip(make_zip(tmp_path / "a.zip"), source, MANIFEST, VERSION_FILE)
    assert result[-1] == "a role file in the source is not UTF-8 text"


@pytest.mark.parametrize("site_map", ["", "tzk_other"])
def test_site_map_root_component_must_match_the_source(
    tmp_path: Path, site_map: str
) -> None:
    path = make_zip(tmp_path / "a.zip", **{"solution.xml": solution(site_map=site_map)})
    assert run(path) == ["the site maps are not the root components of the zip"]


@pytest.mark.parametrize(
    ("entry", "tag"), [(APP_FILE, "AppModule"), (MAP_FILE, "AppModuleSiteMap")]
)
def test_app_file_with_another_root_is_found(
    tmp_path: Path, entry: str, tag: str
) -> None:
    path = make_zip(tmp_path / "a.zip", **{entry: "<other />"})
    assert run(path) == [f"entry {entry} has no {tag} root"]


def test_app_file_that_is_not_xml_is_found(tmp_path: Path) -> None:
    path = make_zip(tmp_path / "a.zip", **{APP_FILE: "<AppModule"})
    assert run(path) == [f"entry {APP_FILE} is not well formed XML"]


@pytest.mark.parametrize("entry", ["customizations.xml", APP_FILE, MAP_FILE])
def test_repeated_entry_name_is_found(tmp_path: Path, entry: str) -> None:
    with pytest.warns(UserWarning, match="Duplicate name"):
        path = make_zip(tmp_path / "a.zip", extra=entry)
    assert run(path) == [f"entry {entry} repeats in the zip"]


def test_hostile_source_file_name_is_escaped(tmp_path: Path) -> None:
    source = tmp_path / "src"
    folder = source / "environmentvariabledefinitions" / "a\u202e\nb"
    folder.mkdir(parents=True)
    (folder / "environmentvariabledefinition.xml").write_bytes(b"<x />")
    (source / "Other").mkdir()
    (source / "Other" / "Customizations.xml").write_bytes(b"<x />")
    result = check_zip(make_zip(tmp_path / "a.zip"), source, MANIFEST, VERSION_FILE)
    assert (
        "entry environmentvariabledefinitions/a\\u202e\\nb/"
        "environmentvariabledefinition.xml is missing"
    ) in result
    assert all(line.isprintable() for line in result)


def test_unreadable_flow_file_in_the_source_is_reported(tmp_path: Path) -> None:
    source = tmp_path / "src"
    (source / "Workflows").mkdir(parents=True)
    data = "<Workflow><JsonFileName>/Workflows/a.json</JsonFileName></Workflow>"
    (source / "Workflows" / "a.json.data.xml").write_text(data, encoding="utf-8")
    result = check_zip(make_zip(tmp_path / "a.zip"), source, MANIFEST, VERSION_FILE)
    assert result[-1] == "a flow file in the source cannot be read"


@pytest.mark.parametrize(
    "entry",
    [
        "Workflows/Other-00000000.json",
        "workflows/other.json",
        "/Workflows/other.json",
        "Workflows\\other.json",
        "./Workflows/other.json",
        f"./{FLOW_ENTRY}",
        FLOW_ENTRY.replace("/", "\\"),
        ".\\Workflows\\other.json",
        "Other/../Workflows/other.json",
        "Workflows//other.json",
        "Other\\extra.xml",
        "./Other/extra.xml",
        "Workflows/",
        "environmentvariabledefinitions/.DS_Store",
        FLOW_ENTRY.lower(),
        "AppModules/other/AppModule.xml",
        "AppModuleSiteMaps/other/AppModuleSiteMap.xml",
        "environmentvariabledefinitions/tzk_other/environmentvariabledefinition.xml",
    ],
)
def test_extra_entry_in_a_compared_folder_is_found(tmp_path: Path, entry: str) -> None:
    parts: dict[str, Any] = {entry: "<x />"}
    path = make_zip(tmp_path / "a.zip", **parts)
    shown = entry.replace("\\", "\\\\")
    assert run(path) == [f"entry {shown} is not in the source"]


def test_extra_entry_outside_the_compared_folders_passes(tmp_path: Path) -> None:
    parts: dict[str, Any] = {"Other/extra.xml": "<x />", "Controls/x/y.js": "x"}
    assert run(make_zip(tmp_path / "a.zip", **parts)) == []


def one_entry(method: int) -> bytearray:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", method) as archive:
        archive.writestr("customizations.xml", customizations() * 20)
    return bytearray(buffer.getvalue())


@pytest.mark.parametrize(
    "method", [zipfile.ZIP_DEFLATED, zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA]
)
def test_corrupt_compressed_entry_is_a_clean_problem(
    tmp_path: Path, method: int
) -> None:
    data = one_entry(method)
    start = 30 + len("customizations.xml") + (9 if method == zipfile.ZIP_LZMA else 0)
    data[start : start + 20] = b"\xff" * 20
    path = tmp_path / "a.zip"
    path.write_bytes(bytes(data))
    assert run(path) == ["entry customizations.xml cannot be read"]


@given(st.data())
@settings(max_examples=400, deadline=None)
def test_damaged_zip_bytes_never_raise(data: st.DataObject) -> None:
    method = data.draw(
        st.sampled_from(
            [
                zipfile.ZIP_STORED,
                zipfile.ZIP_DEFLATED,
                zipfile.ZIP_BZIP2,
                zipfile.ZIP_LZMA,
            ]
        )
    )
    body = one_entry(method)
    places = st.integers(0, len(body) - 1)
    for place, value in data.draw(
        st.lists(st.tuples(places, st.integers(0, 255)), min_size=1, max_size=8)
    ):
        body[place] = value
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "a.zip"
        path.write_bytes(bytes(body))
        assert run(path)


def bad_name(data: bytearray) -> None:
    central = data.index(b"PK\x01\x02")
    data[central + 9] |= 0x08
    data[central + 46] = 0xFF


def new_version(data: bytearray) -> None:
    data[data.index(b"PK\x01\x02") + 6] = 99


@pytest.mark.parametrize("damage", [bad_name, new_version])
def test_zip_that_cannot_be_opened_is_a_clean_problem(
    tmp_path: Path, damage: Callable[[bytearray], None]
) -> None:
    data = one_entry(zipfile.ZIP_STORED)
    damage(data)
    path = tmp_path / "a.zip"
    path.write_bytes(bytes(data))
    assert run(path) == ["the file is not a readable zip"]


@pytest.mark.parametrize(("offset", "value"), [(10, 99), (8, 1)])
def test_unknown_method_or_encrypted_entry_is_a_clean_problem(
    tmp_path: Path, offset: int, value: int
) -> None:
    data = one_entry(zipfile.ZIP_STORED)
    data[data.index(b"PK\x01\x02") + offset] = value
    path = tmp_path / "a.zip"
    path.write_bytes(bytes(data))
    assert run(path) == ["entry customizations.xml cannot be read"]
