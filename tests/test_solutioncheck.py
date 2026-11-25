import os
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

import pytest
from hypothesis import HealthCheck, event, given, settings
from hypothesis import strategies as st
from tools.gen_entities import expected

from ledgerpower.solutioncheck import (
    MAX_BYTES,
    Checker,
    Finding,
    Table,
    check_solution,
    main,
)
from tests.solution_support import (
    APP,
    APPROVER,
    CLERK,
    INVOICE,
    READER,
    SOURCE,
    STUBS,
    VENDOR,
    VENDOR_LINKS,
    add_privilege,
    copy_solution,
    edit,
)

READ_FILES = sorted([*expected(), APP])
CLERK_ID = '<Role id="{00c0faf7-f315-5281-b643-e277cc471c07}" />'
GHOST_ID = '<Role id="{00000000-0000-0000-0000-000000000000}" />'


def found(root: Path) -> list[tuple[str, str]]:
    return [(f.file, f.rule) for f in check_solution(root)]


def test_shipped_files_give_zero_findings() -> None:
    assert len(READ_FILES) == 10
    assert check_solution(SOURCE) == []


def test_read_files_are_the_files_on_disk() -> None:
    on_disk = {
        p.relative_to(SOURCE).as_posix()
        for folder in ("Entities", "Roles", "Other/Relationships", "AppModules")
        for p in (SOURCE / folder).rglob("*.xml")
        if "SavedQueries" not in p.parts
    }
    assert on_disk | {STUBS} == set(READ_FILES)


CASES = [
    pytest.param(
        VENDOR,
        "<Name>tzk_category</Name>",
        "<Name>category</Name>",
        [(VENDOR, "name-prefix")],
        id="name without prefix",
    ),
    pytest.param(
        VENDOR,
        "<Name>tzk_category</Name>",
        "<Name>tzk_Category</Name>",
        [(VENDOR, "name-prefix")],
        id="name with upper case",
    ),
    pytest.param(
        VENDOR,
        "<Name>tzk_category</Name>",
        "<Name>tzk_vendorcode</Name>",
        [(VENDOR, "name-unique")],
        id="repeated column name",
    ),
    pytest.param(
        INVOICE,
        '<optionset Name="tzk_invoice_status">',
        '<optionset Name="tzk_invoice">',
        [(INVOICE, "name-unique")],
        id="choice name repeats a table name",
    ),
    pytest.param(
        VENDOR,
        "PrimaryName|ValidForAdvancedFind",
        "ValidForAdvancedFind",
        [(VENDOR, "primary-name")],
        id="no primary name",
    ),
    pytest.param(
        VENDOR,
        "<DisplayMask>ValidForAdvancedFind|ValidForCreate|ValidForUpdate|ValidForRead</DisplayMask><IsCustomField>1</IsCustomField><MaxLength>50",
        "<DisplayMask>PrimaryName|ValidForRead</DisplayMask><IsCustomField>1</IsCustomField><MaxLength>50",
        [(VENDOR, "primary-name")],
        id="two primary names",
    ),
    pytest.param(
        INVOICE,
        "<Type>nvarchar</Type><Name>tzk_vendorname</Name>",
        "<Type>lookup</Type><Name>tzk_vendorname</Name>",
        [(INVOICE, "lookup-target")],
        id="lookup without relationship",
    ),
    pytest.param(
        VENDOR_LINKS,
        "<ReferencedEntityName>tzk_vendor</ReferencedEntityName>",
        "<ReferencedEntityName>tzk_other</ReferencedEntityName>",
        [(INVOICE, "lookup-target"), (VENDOR_LINKS, "relationship-ends")],
        id="lookup points outside the solution",
    ),
    pytest.param(
        VENDOR_LINKS,
        "<ReferencedAttributeName>tzk_vendorid</ReferencedAttributeName>",
        "<ReferencedAttributeName></ReferencedAttributeName>",
        [(VENDOR_LINKS, "relationship-ends")],
        id="relationship without referenced column",
    ),
    pytest.param(
        VENDOR_LINKS,
        "<ReferencedAttributeName>tzk_vendorid</ReferencedAttributeName>",
        "<ReferencedAttributeName>tzk_vendorcode</ReferencedAttributeName>",
        [(VENDOR_LINKS, "relationship-ends")],
        id="referenced column is not a key",
    ),
    pytest.param(
        VENDOR_LINKS,
        "<ReferencingAttributeName>tzk_vendor</ReferencingAttributeName>",
        "<ReferencingAttributeName>tzk_missing</ReferencingAttributeName>",
        [(INVOICE, "lookup-target"), (VENDOR_LINKS, "relationship-ends")],
        id="referencing column does not exist",
    ),
    pytest.param(
        STUBS,
        '  <EntityRelationship Name="tzk_vendor_tzk_invoice" />\n',
        "",
        [(VENDOR_LINKS, "relationship-ends")],
        id="relationship not listed",
    ),
    pytest.param(
        STUBS,
        '  <EntityRelationship Name="tzk_vendor_tzk_invoice" />\n',
        '  <EntityRelationship Name="tzk_vendor_tzk_invoice" />\n'
        '  <EntityRelationship Name="tzk_ghost" />\n',
        [(STUBS, "relationship-ends")],
        id="relationship listed but not defined",
    ),
    pytest.param(
        STUBS,
        '  <EntityRelationship Name="tzk_vendor_tzk_invoice" />\n',
        '  <EntityRelationship Name="tzk_vendor_tzk_invoice" />\n'
        '  <EntityRelationship Name="tzk_vendor_tzk_invoice" />\n',
        [],
        id="a repeated stub is not an error by itself",
    ),
    pytest.param(
        VENDOR_LINKS,
        '<EntityRelationship Name="tzk_vendor_tzk_invoice">',
        '<EntityRelationship Name="tzk_invoice_tzk_approval">',
        [(VENDOR_LINKS, "name-unique"), (STUBS, "relationship-ends")],
        id="repeated relationship name",
    ),
    pytest.param(
        VENDOR_LINKS,
        "<CascadeDelete>Restrict</CascadeDelete>",
        "<CascadeDelete>Cascade</CascadeDelete>",
        [(VENDOR_LINKS, "relationship-cascade")],
        id="cascade delete",
    ),
    pytest.param(
        VENDOR_LINKS,
        "<CascadeDelete>Restrict</CascadeDelete>",
        "<CascadeDelete>RemoveLink</CascadeDelete>",
        [(VENDOR_LINKS, "relationship-cascade")],
        id="remove link on delete",
    ),
    pytest.param(
        VENDOR_LINKS,
        "<CascadeDelete>Restrict</CascadeDelete>",
        "",
        [(VENDOR_LINKS, "relationship-cascade")],
        id="no cascade delete element",
    ),
    pytest.param(
        INVOICE,
        '<option value="512900001">',
        '<option value="512900000">',
        [(INVOICE, "option-value")],
        id="repeated option value",
    ),
    pytest.param(
        INVOICE,
        "<Type>nvarchar</Type><Name>tzk_vendorname</Name>",
        "<Type>memo</Type><Name>tzk_vendorname</Name>",
        [(INVOICE, "column-type")],
        id="unknown column type",
    ),
    pytest.param(
        INVOICE,
        '<option value="512900001">',
        '<option value="0512900000">',
        [(INVOICE, "option-value")],
        id="option value repeated with a leading zero",
    ),
    pytest.param(
        INVOICE,
        '<option value="512900001">',
        '<option value="+512900000">',
        [(INVOICE, "option-value")],
        id="option value with a plus sign",
    ),
    pytest.param(
        INVOICE,
        '<option value="512900001">',
        '<option value="2147483648">',
        [(INVOICE, "option-value")],
        id="option value above the integer maximum",
    ),
    pytest.param(
        INVOICE,
        '<option value="512900001">',
        '<option value="">',
        [(INVOICE, "option-value")],
        id="option value empty",
    ),
    pytest.param(
        INVOICE,
        '<option value="512900001">',
        '<option value="2147483647">',
        [],
        id="option value at the integer maximum",
    ),
    pytest.param(
        INVOICE,
        "<MaxValue>21474836.47</MaxValue>",
        "<MaxValue>21474836.48</MaxValue>",
        [(INVOICE, "money-limit")],
        id="currency maximum one cent too high",
    ),
    pytest.param(
        INVOICE,
        "<MaxValue>21474836.47</MaxValue>",
        "<MaxValue>21474836.470</MaxValue>",
        [],
        id="currency maximum written with an extra zero",
    ),
    pytest.param(
        INVOICE,
        "<MaxValue>21474836.47</MaxValue>",
        "<MaxValue>NaN</MaxValue>",
        [(INVOICE, "money-limit")],
        id="currency maximum not a number",
    ),
    pytest.param(
        INVOICE,
        "<MaxValue>21474836.47</MaxValue>",
        "<MaxValue>lots</MaxValue>",
        [(INVOICE, "money-limit")],
        id="currency maximum is a word",
    ),
    pytest.param(
        INVOICE,
        "<MaxValue>21474836.47</MaxValue>",
        "",
        [(INVOICE, "money-limit")],
        id="currency maximum missing",
    ),
    pytest.param(
        INVOICE,
        "<MaxValue>2147483647</MaxValue>",
        "<MaxValue>2147483648</MaxValue>",
        [(INVOICE, "money-limit")],
        id="cents maximum one too high",
    ),
    pytest.param(
        INVOICE,
        "<MaxValue>2147483647</MaxValue>",
        "<MaxValue>" + "9" * 41 + "</MaxValue>",
        [(INVOICE, "money-limit")],
        id="cents maximum with too many digits",
    ),
    pytest.param(
        INVOICE,
        "<MinValue>0</MinValue><MaxValue>2147483647</MaxValue>",
        "<MinValue>-1</MinValue><MaxValue>2147483647</MaxValue>",
        [(INVOICE, "money-limit")],
        id="cents minimum below zero",
    ),
    pytest.param(
        VENDOR_LINKS,
        "<CascadeAssign>NoCascade</CascadeAssign>",
        "<CascadeAssign>Cascade</CascadeAssign>",
        [(VENDOR_LINKS, "relationship-cascade")],
        id="cascade assign",
    ),
    pytest.param(
        VENDOR_LINKS,
        "<CascadeAssign>NoCascade</CascadeAssign>",
        "",
        [(VENDOR_LINKS, "relationship-cascade")],
        id="no cascade assign element",
    ),
    pytest.param(
        CLERK,
        CLERK_ID.removeprefix("<Role ").removesuffix(" />"),
        'id=""',
        [(CLERK, "role-id"), (APP, "app-role"), (APP, "app-role")],
        id="role with an empty id",
    ),
    pytest.param(
        CLERK,
        CLERK_ID.removeprefix("<Role ").removesuffix(" />"),
        'id="{3ccc255d-d9c5-5ae3-8674-5fdc8e84c050}"',
        [(CLERK, "role-id"), (APP, "app-role")],
        id="two roles with the same id",
    ),
    pytest.param(
        APP,
        '    <AppModuleComponent type="1" schemaName="tzk_vendor" />\n',
        "",
        [(APP, "app-component")],
        id="app leaves out a table",
    ),
    pytest.param(
        APP,
        '<AppModuleComponent type="1" schemaName="tzk_vendor" />',
        '<AppModuleComponent type="1" schemaName="tzk_ghost" />',
        [(APP, "app-component"), (APP, "app-component")],
        id="app names a table outside the solution",
    ),
    pytest.param(
        APP,
        CLERK_ID,
        GHOST_ID,
        [(APP, "app-role"), (APP, "app-role")],
        id="app maps a role id that no role file has",
    ),
    pytest.param(
        CLERK,
        CLERK_ID.removeprefix("<Role ").removesuffix(" />"),
        'id="{00000000-0000-0000-0000-000000000000}"',
        [(APP, "app-role"), (APP, "app-role")],
        id="role file id differs from the app",
    ),
]


@pytest.mark.parametrize(("name", "old", "new", "want"), CASES)
def test_one_negative_fixture_per_rule(
    tmp_path: Path, name: str, old: str, new: str, want: list[tuple[str, str]]
) -> None:
    root = copy_solution(tmp_path / "s")
    edit(root, name, old, new)
    assert sorted(found(root)) == sorted(want)


ROLE_CASES = [
    pytest.param(
        CLERK,
        "prvDeletetzk_invoice",
        "Global",
        [(CLERK, "role-delete")],
        id="global delete",
    ),
    pytest.param(
        READER,
        "prvDeletetzk_vendor",
        "Global",
        [(READER, "role-delete"), (READER, "role-reader-write")],
        id="reader with global delete",
    ),
    pytest.param(
        CLERK,
        "prvDeletetzk_invoice",
        "Local",
        [(CLERK, "role-delete")],
        id="local delete",
    ),
    pytest.param(
        CLERK,
        "prvDeletetzk_vendor",
        "Deep",
        [(CLERK, "role-delete")],
        id="deep delete",
    ),
    pytest.param(
        APPROVER,
        "prvDeletetzk_approval",
        "Basic",
        [(APPROVER, "role-delete")],
        id="basic delete",
    ),
    pytest.param(
        CLERK,
        "prvWritetzk_approval",
        "Local",
        [(CLERK, "role-approval-write")],
        id="clerk writes approval",
    ),
    pytest.param(
        CLERK,
        "prvAppendtzk_approval",
        "Basic",
        [(CLERK, "role-approval-write")],
        id="clerk appends approval",
    ),
    pytest.param(
        APPROVER,
        "prvCreatetzk_invoice",
        "Local",
        [(APPROVER, "role-invoice-create")],
        id="approver creates invoice",
    ),
    pytest.param(
        APPROVER,
        "prvAssigntzk_invoice",
        "Basic",
        [],
        id="approver may assign an invoice",
    ),
    pytest.param(
        READER,
        "prvWritetzk_vendor",
        "Local",
        [(READER, "role-reader-write")],
        id="reader writes",
    ),
    pytest.param(
        READER,
        "prvReadtzk_other",
        "Global",
        [(READER, "role-privilege")],
        id="privilege on a table outside the solution",
    ),
    pytest.param(
        READER,
        "prvReadtzk_vendor",
        "Basic",
        [(READER, "role-privilege")],
        id="repeated privilege",
    ),
    pytest.param(
        READER,
        "prvReadtzk_vendor",
        "Everyone",
        [(READER, "role-privilege")],
        id="unknown level",
    ),
    pytest.param(
        READER,
        "prvFlytzk_vendor",
        "Basic",
        [(READER, "role-privilege")],
        id="unknown verb",
    ),
    pytest.param(
        READER,
        "prvReadtzk_vendor\n",
        "Basic",
        [(READER, "role-privilege")],
        id="trailing newline in a privilege name",
    ),
]


@pytest.mark.parametrize(("role", "privilege", "level", "want"), ROLE_CASES)
def test_role_rules(
    tmp_path: Path,
    role: str,
    privilege: str,
    level: str,
    want: list[tuple[str, str]],
) -> None:
    root = copy_solution(tmp_path / "s")
    add_privilege(root, role, privilege, level)
    assert sorted(found(root)) == sorted(want)


def test_role_without_a_table_is_a_finding(tmp_path: Path) -> None:
    root = copy_solution(tmp_path / "s")
    edit(
        root,
        READER,
        '    <RolePrivilege name="prvReadtzk_approval" level="Global" />\n',
        "",
    )
    result = check_solution(root)
    assert result == [
        Finding(
            READER,
            "role-table-missing",
            "role Ledgerpower Reader has no privilege on tzk_approval",
        )
    ]


def test_missing_role_is_a_finding(tmp_path: Path) -> None:
    root = copy_solution(tmp_path / "s")
    (root / READER).unlink()
    reader_id = "{8d5ef5c1-f23a-5e50-a1c2-0c2edc073500}"
    assert check_solution(root) == [
        Finding("Roles", "role-missing", "no role named for reader"),
        Finding(APP, "app-role", f"app maps role id {reader_id} with no role"),
    ]


def test_repeated_role_name_is_a_finding(tmp_path: Path) -> None:
    root = copy_solution(tmp_path / "s")
    data = (root / READER).read_bytes()
    (root / "Roles" / "Copy.xml").write_bytes(data)
    assert sorted(found(root)) == [(READER, "name-unique"), (READER, "role-id")]


def test_removing_a_table_file_is_seen_in_every_part(tmp_path: Path) -> None:
    root = copy_solution(tmp_path / "s")
    (root / VENDOR).unlink()
    rules = Counter(rule for _, rule in found(root))
    assert rules == {
        "file": 1,
        "lookup-target": 1,
        "relationship-ends": 1,
        "role-privilege": 7,
        "app-component": 1,
    }


def test_shapeless_entity_is_a_finding(tmp_path: Path) -> None:
    root = copy_solution(tmp_path / "s")
    (root / VENDOR).write_text("<Entity><Name></Name></Entity>", encoding="utf-8")
    assert found(root)[0] == (VENDOR, "xml-shape")


def test_wrong_root_tag_is_a_finding(tmp_path: Path) -> None:
    root = copy_solution(tmp_path / "s")
    (root / READER).write_text('<Other name="x" />', encoding="utf-8")
    assert (READER, "xml-shape") in found(root)


def test_missing_folder_is_a_finding(tmp_path: Path) -> None:
    assert check_solution(tmp_path / "nothing") == [
        Finding("", "root", "solution folder not found or a link")
    ]


def test_link_to_the_folder_is_a_finding(tmp_path: Path) -> None:
    copy_solution(tmp_path / "real")
    (tmp_path / "link").symlink_to(tmp_path / "real")
    assert check_solution(tmp_path / "link")[0].rule == "root"


def test_empty_folder_reports_each_missing_part(tmp_path: Path) -> None:
    (tmp_path / "empty").mkdir()
    assert sorted(found(tmp_path / "empty")) == [
        ("Other/Relationships.xml", "file"),
        ("Roles", "role-missing"),
        ("Roles", "role-missing"),
        ("Roles", "role-missing"),
    ]


def test_doctype_is_refused(tmp_path: Path) -> None:
    root = copy_solution(tmp_path / "s")
    bomb = '<!DOCTYPE a [<!ENTITY x "yyyy">]><Role name="x">&x;</Role>'
    (root / READER).write_text(bomb, encoding="utf-8")
    assert (READER, "xml-parse") in found(root)


def test_entity_without_doctype_is_refused_too(tmp_path: Path) -> None:
    root = copy_solution(tmp_path / "s")
    (root / READER).write_text(
        '<Role name="a"><!ENTITY x "y"></Role>', encoding="utf-8"
    )
    assert (READER, "xml-parse") in found(root)


def test_link_file_is_refused(tmp_path: Path) -> None:
    root = copy_solution(tmp_path / "s")
    target = tmp_path / "outside.xml"
    target.write_bytes((root / READER).read_bytes())
    (root / READER).unlink()
    (root / READER).symlink_to(target)
    assert (READER, "file") in found(root)


def test_link_folder_is_refused(tmp_path: Path) -> None:
    root = copy_solution(tmp_path / "s")
    other = tmp_path / "other"
    other.mkdir()
    (root / "Entities" / "tzk_link").symlink_to(other)
    assert ("Entities/tzk_link", "file") in found(root)


def test_pipe_instead_of_file_is_refused(tmp_path: Path) -> None:
    root = copy_solution(tmp_path / "s")
    (root / READER).unlink()
    os.mkfifo(root / READER)
    result = check_solution(root)
    assert Finding(READER, "file", "not a regular file") in result


def test_folder_instead_of_file_is_refused(tmp_path: Path) -> None:
    root = copy_solution(tmp_path / "s")
    (root / READER).unlink()
    (root / READER).mkdir()
    assert Finding(READER, "file", "not a regular file") in check_solution(root)


def test_size_limit_has_an_exact_edge(tmp_path: Path) -> None:
    root = copy_solution(tmp_path / "s")
    filler = " " * (MAX_BYTES - len(b'<Role name="Ledgerpower Reader"></Role>'))
    body = f'<Role name="Ledgerpower Reader">{filler}</Role>'
    (root / READER).write_text(body, encoding="utf-8")
    assert len(body.encode()) == MAX_BYTES
    assert (READER, "file") not in found(root)
    (root / READER).write_text(body + " ", encoding="utf-8")
    message = f"file is larger than {MAX_BYTES} bytes"
    assert Finding(READER, "file", message) in check_solution(root)


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read any file")
def test_unreadable_file_is_refused(tmp_path: Path) -> None:
    root = copy_solution(tmp_path / "s")
    (root / READER).chmod(0)
    try:
        assert (READER, "file") in found(root)
    finally:
        (root / READER).chmod(0o644)


def test_hostile_file_name_is_escaped(tmp_path: Path) -> None:
    root = copy_solution(tmp_path / "s")
    name = "bad\x1b[31m\u202ename" + "x" * 200 + ".xml"
    (root / "Roles" / name).write_text("<Role", encoding="utf-8")
    hits = [f for f in check_solution(root) if f.rule == "xml-parse"]
    assert len(hits) == 1
    assert hits[0].file.isascii()
    assert hits[0].file.isprintable()
    assert "\\x1b" in hits[0].file
    assert len(hits[0].file) <= 80


BOMB = '<!DOCTYPE a [<!ENTITY x "yyyy">]><Role name="x">&x;</Role>'


@pytest.mark.parametrize(
    ("data", "message"),
    [
        pytest.param(
            BOMB.encode("utf-16"), "XML is not UTF-8 text", id="utf-16 with a mark"
        ),
        pytest.param(
            BOMB.encode("utf-16-le"), "XML is not UTF-8 text", id="utf-16 no mark"
        ),
        pytest.param(
            BOMB.encode("utf-16-be"), "XML is not UTF-8 text", id="utf-16 big end"
        ),
        pytest.param(
            BOMB.encode("utf-32"), "XML is not UTF-8 text", id="utf-32 with a mark"
        ),
        pytest.param(
            b"\xef\xbb\xbf" + BOMB.encode(),
            "a document type or entity is not allowed",
            id="utf-8 mark and a document type",
        ),
        pytest.param(
            '<Role name="\xe9" />'.encode("latin-1"),
            "XML is not UTF-8 text",
            id="latin-1 text",
        ),
    ],
)
def test_only_utf8_is_read(tmp_path: Path, data: bytes, message: str) -> None:
    root = copy_solution(tmp_path / "s")
    (root / READER).write_bytes(data)
    assert Finding(READER, "xml-parse", message) in check_solution(root)


def test_utf8_mark_is_accepted(tmp_path: Path) -> None:
    root = copy_solution(tmp_path / "s")
    (root / READER).write_bytes(b"\xef\xbb\xbf" + (root / READER).read_bytes())
    assert check_solution(root) == []


def test_declared_encoding_does_not_change_the_reading(tmp_path: Path) -> None:
    root = copy_solution(tmp_path / "s")
    text = (root / READER).read_text(encoding="utf-8")
    declared = text.replace('encoding="utf-8"', 'encoding="utf-16"')
    assert declared != text
    (root / READER).write_text(declared, encoding="utf-8")
    assert check_solution(root) == []


def test_cli_prints_ok_for_the_shipped_files(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main([str(SOURCE)]) == 0
    assert capsys.readouterr().out == "solution check ok\n"


def test_cli_prints_each_finding(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = copy_solution(tmp_path / "s")
    add_privilege(root, CLERK, "prvDeletetzk_invoice", "Global")
    assert main([str(root)]) == 1
    message = "role Ledgerpower Clerk can delete tzk_invoice at Global"
    assert capsys.readouterr().out == f"{CLERK}: role-delete: {message}\n"


@pytest.mark.parametrize("args", [[], ["a", "b"]])
def test_cli_usage_error(args: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    assert main(args) == 2
    assert "usage" in capsys.readouterr().out


def naive_parse_fails(data: bytes) -> bool:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return True
    if b"\x00" in data or "<!DOCTYPE" in text or "<!ENTITY" in text:
        return True
    try:
        ET.fromstring(text)
    except Exception:
        return True
    return False


@pytest.fixture(scope="module")
def originals() -> dict[str, bytes]:
    return {name: (SOURCE / name).read_bytes() for name in READ_FILES}


@settings(
    max_examples=60,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
@given(st.sampled_from(READ_FILES), st.binary(max_size=300))
def test_random_bytes_never_raise_and_agree_with_a_plain_parse(
    originals: dict[str, bytes], name: str, data: bytes
) -> None:
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        for key, value in originals.items():
            path = root / key
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(value)
        (root / name).write_bytes(data)
        result = check_solution(root)
    parse_hits = [f for f in result if f.rule == "xml-parse" and f.file == name]
    bad = naive_parse_fails(data)
    event(f"parse fails: {bad}")
    assert bool(parse_hits) == bad
    assert all(isinstance(f, Finding) for f in result)


@settings(
    max_examples=60,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
@given(st.sampled_from(READ_FILES), st.data())
def test_cut_off_xml_gives_a_finding_for_that_file(
    originals: dict[str, bytes], name: str, data: st.DataObject
) -> None:
    whole = originals[name].rstrip()
    cut = data.draw(st.integers(min_value=0, max_value=len(whole) - 1))
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        for key, value in originals.items():
            path = root / key
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(value)
        (root / name).write_bytes(whole[:cut])
        result = check_solution(root)
    assert Finding(name, "xml-parse", "XML is not well formed") in result


@settings(max_examples=40, deadline=None)
@given(
    st.sampled_from(READ_FILES),
    st.integers(min_value=0, max_value=0o777),
    st.booleans(),
)
def test_random_modes_never_raise(
    originals: dict[str, bytes], name: str, mode: int, on_folder: bool
) -> None:
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        for key, value in originals.items():
            path = root / key
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(value)
        target = (root / name).parent if on_folder else root / name
        target.chmod(mode)
        try:
            result = check_solution(root)
        finally:
            target.chmod(0o755)
        assert isinstance(result, list)


VERBS = ["Create", "Read", "Write", "Delete", "Append", "AppendTo", "Assign", "Share"]
TABLES = ["tzk_vendor", "tzk_invoice", "tzk_approval"]
privileges = st.lists(
    st.tuples(
        st.sampled_from(VERBS),
        st.sampled_from(TABLES),
        st.sampled_from(["Basic", "Local", "Deep", "Global"]),
    ),
    max_size=12,
    unique_by=lambda row: (row[0], row[1]),
)


def naive_expected(word: str, rows: list[tuple[str, str, str]]) -> Counter[str]:
    result: Counter[str] = Counter()
    for verb, table, _ in rows:
        result["role-delete"] += verb == "Delete"
        result["role-approval-write"] += (
            word == "clerk" and table == "tzk_approval" and verb != "Read"
        )
        result["role-invoice-create"] += (
            word == "approver" and table == "tzk_invoice" and verb == "Create"
        )
        result["role-reader-write"] += word == "reader" and verb != "Read"
    touched = {table for _, table, _ in rows}
    result["role-table-missing"] += len(set(TABLES) - touched)
    return +result


def write_role(root: Path, word: str, rows: list[tuple[str, str, str]]) -> None:
    items = "".join(
        f'<RolePrivilege name="prv{v}{t}" level="{lv}" />' for v, t, lv in rows
    )
    path = root / f"Roles/Ledgerpower {word.title()}.xml"
    role_id = ET.fromstring(path.read_bytes()).get("id", "")
    text = f'<Role id="{role_id}" name="Ledgerpower {word.title()}">'
    text += f"<RolePrivileges>{items}</RolePrivileges></Role>"
    path.write_text(text, encoding="utf-8")


@settings(max_examples=80, deadline=None)
@given(privileges, privileges, privileges)
def test_role_rules_match_a_naive_count(
    clerk: list[tuple[str, str, str]],
    approver: list[tuple[str, str, str]],
    reader: list[tuple[str, str, str]],
) -> None:
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder) / "s"
        copy_solution(root)
        sets = {"clerk": clerk, "approver": approver, "reader": reader}
        for word, rows in sets.items():
            write_role(root, word, rows)
        result = Counter(f.rule for f in check_solution(root))
    want: Counter[str] = Counter()
    for word, rows in sets.items():
        want += naive_expected(word, rows)
    event(f"findings: {sum(want.values()) > 0}")
    assert result == want


def test_stray_files_are_ignored(tmp_path: Path) -> None:
    root = copy_solution(tmp_path / "s")
    (root / "Entities" / "notes.txt").write_text("x", encoding="utf-8")
    (root / "Roles" / "notes.txt").write_text("x", encoding="utf-8")
    (root / "Other" / "Relationships" / "notes.txt").write_text("x", encoding="utf-8")
    assert check_solution(root) == []


def test_role_kind_comes_from_the_last_word_of_the_name(tmp_path: Path) -> None:
    root = copy_solution(tmp_path / "s")
    edit(root, READER, 'name="Ledgerpower Reader"', 'name="Ledgerpower Reader Plus"')
    assert check_solution(root) == [
        Finding(
            READER,
            "role-kind",
            "role Ledgerpower Reader Plus is not named for clerk, approver or reader",
        ),
        Finding("Roles", "role-missing", "no role named for reader"),
    ]
    edit(root, READER, 'name="Ledgerpower Reader Plus"', 'name="Ledgerpower Clerk"')
    assert sorted(found(root)) == [("Roles", "role-missing"), (READER, "name-unique")]


def test_read_failure_in_the_middle_is_a_finding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = copy_solution(tmp_path / "s")

    def fail(fd: int, size: int) -> bytes:
        raise OSError("boom")

    monkeypatch.setattr(os, "read", fail)
    result = check_solution(root)
    assert Finding(READER, "file", "cannot read the file") in result


def test_listing_failure_is_a_finding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = copy_solution(tmp_path / "s")

    def fail(self: Checker) -> None:
        raise OSError("boom")

    monkeypatch.setattr(Checker, "read_tables", fail)
    assert check_solution(root) == [Finding("", "file", "folder could not be read")]


def test_unknown_role_kind_is_a_finding(tmp_path: Path) -> None:
    root = copy_solution(tmp_path / "s")
    rows = [
        ("Read", "tzk_vendor", "Global"),
        ("Create", "tzk_invoice", "Local"),
        ("Write", "tzk_approval", "Local"),
    ]
    items = "".join(
        f'<RolePrivilege name="prv{v}{t}" level="{lv}" />' for v, t, lv in rows
    )
    text = '<Role id="{11111111-1111-1111-1111-111111111111}" '
    text += f'name="Ledgerpower Auditor"><RolePrivileges>{items}'
    text += "</RolePrivileges></Role>"
    (root / "Roles" / "Ledgerpower Auditor.xml").write_text(text, encoding="utf-8")
    assert check_solution(root) == [
        Finding(
            "Roles/Ledgerpower Auditor.xml",
            "role-kind",
            "role Ledgerpower Auditor is not named for clerk, approver or reader",
        ),
        Finding(APP, "app-role", "app does not map role Ledgerpower Auditor"),
    ]


def test_app_with_a_wrong_root_is_a_finding(tmp_path: Path) -> None:
    root = copy_solution(tmp_path / "s")
    (root / APP).write_text("<Other />", encoding="utf-8")
    assert check_solution(root) == [
        Finding(APP, "xml-shape", "AppModule root is missing")
    ]


def test_approver_write_on_invoices_is_not_checked(tmp_path: Path) -> None:
    root = copy_solution(tmp_path / "s")
    held = ET.fromstring((root / APPROVER).read_bytes())
    names = {p.get("name") for p in held.findall("RolePrivileges/RolePrivilege")}
    assert {"prvWritetzk_invoice", "prvAppendtzk_invoice"} <= names
    assert check_solution(root) == []


@given(
    st.lists(
        st.tuples(st.integers(min_value=0, max_value=5), st.integers(0, 3)),
        max_size=8,
    )
)
def test_option_values_compare_as_integers(rows: list[tuple[int, int]]) -> None:
    values = ["0" * zeros + str(number) for number, zeros in rows]
    checker = Checker(Path("."))
    table = Table("tzk_x", "f.xml")
    checker.check_options(table, "tzk_x_choice", values)
    numbers = [number for number, _ in rows]
    repeated = len(set(numbers)) != len(numbers)
    assert [f.rule for f in checker.findings] == (["option-value"] if repeated else [])
