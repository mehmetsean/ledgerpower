import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from tools.gen_entities import (
    TABLES,
    Column,
    expected,
    kind_parts,
    listed,
    main,
    problems,
    write_file,
)

from tests.solution_support import (
    APPROVER,
    CLERK,
    INVOICE,
    READER,
    SOURCE,
    VENDOR,
    copy_solution,
)


def attributes(name: str) -> dict[str, ET.Element]:
    root = ET.fromstring((SOURCE / name).read_text(encoding="utf-8"))
    items = root.findall("EntityInfo/entity/attributes/attribute")
    return {(i.findtext("Name") or ""): i for i in items}


def test_shipped_files_equal_a_fresh_run() -> None:
    assert len(expected()) == 9
    assert problems(SOURCE) == []


def test_write_into_an_empty_folder_gives_the_same_bytes(tmp_path: Path) -> None:
    assert main(["--root", str(tmp_path)]) == 0
    for name in expected():
        assert (tmp_path / name).read_bytes() == (SOURCE / name).read_bytes()
    assert problems(tmp_path) == []


def test_write_twice_keeps_the_bytes(tmp_path: Path) -> None:
    main(["--root", str(tmp_path)])
    first = {n: (tmp_path / n).read_bytes() for n in expected()}
    main(["--root", str(tmp_path)])
    assert {n: (tmp_path / n).read_bytes() for n in expected()} == first


def test_check_sees_a_changed_file(tmp_path: Path) -> None:
    root = copy_solution(tmp_path / "s")
    path = root / VENDOR
    path.write_text(path.read_text(encoding="utf-8") + " ", encoding="utf-8")
    assert problems(root) == [f"differs: {VENDOR}"]
    assert main(["--check", "--root", str(root)]) == 1


def test_check_sees_a_missing_and_an_extra_file(tmp_path: Path) -> None:
    root = copy_solution(tmp_path / "s")
    (root / READER).rename(root / "Roles" / "Other.xml")
    assert problems(root) == [f"missing: {READER}", "extra: Roles/Other.xml"]


def test_check_sees_an_extra_table(tmp_path: Path) -> None:
    root = copy_solution(tmp_path / "s")
    folder = root / "Entities" / "tzk_extra"
    folder.mkdir()
    (folder / "Entity.xml").write_text("<Entity />", encoding="utf-8")
    assert problems(root) == ["extra: Entities/tzk_extra/Entity.xml"]


def test_check_passes_on_the_shipped_folder(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--check"]) == 0
    assert capsys.readouterr().out == ""


def test_write_refuses_a_linked_file(tmp_path: Path) -> None:
    other = tmp_path / "other.xml"
    other.write_text("keep", encoding="utf-8")
    (tmp_path / "Roles").mkdir()
    (tmp_path / "Roles" / "a.xml").symlink_to(other)
    with pytest.raises(OSError, match=re.escape("link not allowed: Roles/a.xml")):
        write_file(tmp_path, "Roles/a.xml", "new")
    assert other.read_text(encoding="utf-8") == "keep"


def test_write_refuses_a_linked_folder(tmp_path: Path) -> None:
    other = tmp_path / "other"
    other.mkdir()
    (tmp_path / "Roles").symlink_to(other)
    with pytest.raises(OSError, match=re.escape("link not allowed: Roles/a.xml")):
        write_file(tmp_path, "Roles/a.xml", "new")
    assert list(other.iterdir()) == []


def test_write_refuses_a_link_higher_up_inside_the_root(tmp_path: Path) -> None:
    other = tmp_path / "other"
    (other / "a").mkdir(parents=True)
    (tmp_path / "Entities").symlink_to(other)
    message = "link not allowed: Entities/a/Entity.xml"
    with pytest.raises(OSError, match=f"^{re.escape(message)}$"):
        write_file(tmp_path, "Entities/a/Entity.xml", "new")
    assert list((other / "a").iterdir()) == []


def test_money_has_two_decimals_and_integer_cents_beside_it() -> None:
    columns = attributes(INVOICE)
    amount = columns["tzk_amount"]
    cents = columns["tzk_amountcents"]
    assert amount.findtext("Type") == "money"
    assert amount.findtext("Precision") == "2"
    assert cents.findtext("Type") == "int"
    assert cents.findtext("MaxValue") == "2147483647"


def label_of(option: ET.Element) -> str:
    node = option.find("labels/label")
    assert node is not None
    return node.get("description", "")


def test_status_choice_has_the_four_values_in_order() -> None:
    options = attributes(INVOICE)["tzk_status"].findall("optionset/options/option")
    labels = [label_of(o) for o in options]
    values = [o.get("value") for o in options]
    assert labels == ["Open", "Pending", "Approved", "Rejected"]
    assert values == ["512900000", "512900001", "512900002", "512900003"]


def privileges(name: str) -> set[str]:
    root = ET.fromstring((SOURCE / name).read_text(encoding="utf-8"))
    return {p.get("name", "") for p in root.findall("RolePrivileges/RolePrivilege")}


def test_roles_hold_the_hand_derived_privileges() -> None:
    assert privileges(CLERK) == {
        "prvReadtzk_vendor",
        "prvCreatetzk_vendor",
        "prvWritetzk_vendor",
        "prvAppendtzk_vendor",
        "prvAppendTotzk_vendor",
        "prvReadtzk_invoice",
        "prvCreatetzk_invoice",
        "prvWritetzk_invoice",
        "prvAppendtzk_invoice",
        "prvAppendTotzk_invoice",
        "prvReadtzk_approval",
    }
    assert privileges(APPROVER) == {
        "prvReadtzk_vendor",
        "prvReadtzk_invoice",
        "prvWritetzk_invoice",
        "prvAppendtzk_invoice",
        "prvAppendTotzk_invoice",
        "prvReadtzk_approval",
        "prvCreatetzk_approval",
        "prvWritetzk_approval",
        "prvAppendtzk_approval",
        "prvAppendTotzk_approval",
    }
    assert privileges(READER) == {
        "prvReadtzk_vendor",
        "prvReadtzk_invoice",
        "prvReadtzk_approval",
    }


def test_no_role_can_delete() -> None:
    for name in (CLERK, APPROVER, READER):
        assert not any(p.startswith("prvDelete") for p in privileges(name))


def test_solution_manifest_lists_every_table_and_role_as_a_root_component() -> None:
    text = (SOURCE / "Other" / "Solution.xml").read_text(encoding="utf-8-sig")
    root = ET.fromstring(text)
    items = root.findall("SolutionManifest/RootComponents/RootComponent")
    tables = sorted(i.get("schemaName", "") for i in items if i.get("type") == "1")
    roles = sorted(i.get("id", "") for i in items if i.get("type") == "20")
    assert tables == ["tzk_approval", "tzk_invoice", "tzk_vendor"]
    role_ids = []
    for name in (CLERK, APPROVER, READER):
        role = ET.fromstring((SOURCE / name).read_text(encoding="utf-8"))
        role_ids.append(role.get("id", ""))
    assert roles == sorted(role_ids)
    assert len(roles) == 3


def levels(name: str) -> dict[str, str]:
    root = ET.fromstring((SOURCE / name).read_text(encoding="utf-8"))
    items = root.findall("RolePrivileges/RolePrivilege")
    return {p.get("name", ""): p.get("level", "") for p in items}


def test_read_is_organization_wide_and_the_rest_is_business_unit() -> None:
    for name in (CLERK, APPROVER, READER):
        found = levels(name)
        assert found
        for privilege, level in found.items():
            want = "Global" if privilege.startswith("prvRead") else "Local"
            assert level == want, privilege


def test_relationships_restrict_delete() -> None:
    folder = SOURCE / "Other" / "Relationships"
    total = 0
    for path in sorted(folder.glob("*.xml")):
        root = ET.fromstring(path.read_text(encoding="utf-8"))
        for item in root.findall("EntityRelationship"):
            total += 1
            assert item.findtext("CascadeDelete") == "Restrict"
    assert total == 2


def test_unknown_column_kind_is_refused() -> None:
    table = TABLES[0]
    column = Column("tzk_x", "weird", "X")
    with pytest.raises(ValueError, match=re.escape("unknown column kind weird")):
        kind_parts(table, column)


def test_check_on_an_empty_folder_lists_every_file_as_missing(tmp_path: Path) -> None:
    found = problems(tmp_path)
    assert found == [f"missing: {name}" for name in expected()]
    assert len(found) == 9


def test_listed_ignores_a_relationships_folder_that_is_a_file(tmp_path: Path) -> None:
    (tmp_path / "Other").mkdir()
    (tmp_path / "Other" / "Relationships").write_text("x", encoding="utf-8")
    assert listed(tmp_path) == set()
