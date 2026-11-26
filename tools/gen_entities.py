import argparse
import os
import sys
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import quoteattr

from ledgerpower.files import linked_parent
from ledgerpower.money import MAX_CENTS, cents_to_amount
from ledgerpower.output import run_cli

ROOT = Path(__file__).resolve().parent.parent
SOLUTION = ROOT / "solution" / "src"
OPTION_BASE = 512900000
NAMESPACE = uuid.UUID("6f1c0b0e-3f0a-4a52-9a52-0d9b2f5e7c11")
HEAD = '<?xml version="1.0" encoding="utf-8"?>\n'
MAX_AMOUNT = cents_to_amount(MAX_CENTS)


@dataclass(frozen=True)
class Column:
    name: str
    kind: str
    label: str
    required: bool = False
    max_length: int = 100
    options: tuple[str, ...] = ()


@dataclass(frozen=True)
class Table:
    name: str
    label: str
    plural: str
    description: str
    columns: tuple[Column, ...]
    views: bool = False


@dataclass(frozen=True)
class Relation:
    name: str
    many: str
    one: str
    lookup: str


def name_column(label: str) -> Column:
    return Column("tzk_name", "name", label, required=True, max_length=100)


TABLES = (
    Table(
        "tzk_vendor",
        "Vendor",
        "Vendors",
        "A supplier that sends invoices. Synthetic data only.",
        (
            Column("tzk_vendorid", "primarykey", "Vendor"),
            name_column("Vendor name"),
            Column("tzk_vendorcode", "text", "Vendor code", True, 20),
            Column("tzk_category", "text", "Category", False, 50),
            Column("tzk_termsdays", "int", "Terms in days"),
        ),
    ),
    Table(
        "tzk_invoice",
        "Invoice",
        "Invoices",
        "A vendor invoice waiting for approval or payment. Synthetic data only.",
        (
            Column("tzk_invoiceid", "primarykey", "Invoice"),
            name_column("Invoice number"),
            Column("tzk_vendor", "lookup", "Vendor", True),
            Column("tzk_vendorname", "text", "Vendor name", False, 100),
            Column("tzk_invoicedate", "date", "Invoice date", True),
            Column("tzk_duedate", "date", "Due date", True),
            Column("tzk_amount", "money", "Amount", True),
            Column("tzk_amountcents", "int", "Amount in cents", True),
            Column("tzk_enteredby", "text", "Entered by", True, 100),
            Column(
                "tzk_status",
                "choice",
                "Status",
                True,
                options=("Open", "Pending", "Approved", "Rejected"),
            ),
        ),
        views=True,
    ),
    Table(
        "tzk_approval",
        "Approval",
        "Approvals",
        "One approval decision for one invoice. Synthetic data only.",
        (
            Column("tzk_approvalid", "primarykey", "Approval"),
            name_column("Approval number"),
            Column("tzk_invoice", "lookup", "Invoice", True),
            Column("tzk_approver", "text", "Approver", False, 100),
            Column(
                "tzk_decision",
                "choice",
                "Decision",
                True,
                options=("Approved", "Rejected", "TimedOut", "Missing"),
            ),
            Column("tzk_decidedon", "date", "Decided on"),
        ),
    ),
)

RELATIONS = (
    Relation("tzk_vendor_tzk_invoice", "tzk_invoice", "tzk_vendor", "tzk_vendor"),
    Relation("tzk_invoice_tzk_approval", "tzk_approval", "tzk_invoice", "tzk_invoice"),
)

WRITE_LOCAL = ("Create", "Write", "Append", "AppendTo")
GRANTS: dict[str, dict[str, tuple[str, ...]]] = {
    "Clerk": {
        "tzk_vendor": ("Read", *WRITE_LOCAL),
        "tzk_invoice": ("Read", *WRITE_LOCAL),
        "tzk_approval": ("Read",),
    },
    "Approver": {
        "tzk_vendor": ("Read",),
        "tzk_invoice": ("Read", "Write", "Append", "AppendTo"),
        "tzk_approval": ("Read", *WRITE_LOCAL),
    },
    "Reader": {
        "tzk_vendor": ("Read",),
        "tzk_invoice": ("Read",),
        "tzk_approval": ("Read",),
    },
}


def guid(text: str) -> str:
    return "{" + str(uuid.uuid5(NAMESPACE, text)) + "}"


def names(label: str) -> str:
    return (
        f"<displaynames><displayname description={quoteattr(label)} "
        'languagecode="1033" /></displaynames>'
    )


def option_set(table: Table, column: Column) -> str:
    rows = []
    for index, label in enumerate(column.options):
        rows.append(
            f'<option value="{OPTION_BASE + index}"><labels>'
            f'<label description={quoteattr(label)} languagecode="1033" />'
            "</labels></option>"
        )
    return (
        f'<optionset Name="{table.name}_{column.name.removeprefix("tzk_")}">'
        "<OptionSetType>picklist</OptionSetType><IsGlobal>0</IsGlobal>"
        f"{names(column.label)}<options>{''.join(rows)}</options></optionset>"
    )


def kind_parts(table: Table, column: Column) -> tuple[str, str, str]:
    kind = column.kind
    if kind == "primarykey":
        return "primarykey", "PrimaryKey|ValidForRead", ""
    if kind == "name":
        mask = "PrimaryName|ValidForAdvancedFind|ValidForCreate|ValidForUpdate"
        return "nvarchar", mask, f"<MaxLength>{column.max_length}</MaxLength>"
    mask = "ValidForAdvancedFind|ValidForCreate|ValidForUpdate|ValidForRead"
    if kind == "text":
        return "nvarchar", mask, f"<MaxLength>{column.max_length}</MaxLength>"
    if kind == "date":
        return "datetime", mask, "<Format>date</Format><Behavior>3</Behavior>"
    if kind == "money":
        extra = "<Precision>2</Precision><PrecisionSource>0</PrecisionSource>"
        return (
            "money",
            mask,
            extra + f"<MinValue>0</MinValue><MaxValue>{MAX_AMOUNT}</MaxValue>",
        )
    if kind == "int":
        return "int", mask, f"<MinValue>0</MinValue><MaxValue>{MAX_CENTS}</MaxValue>"
    if kind == "choice":
        return "picklist", mask, option_set(table, column)
    if kind == "lookup":
        return "lookup", mask, "<LookupStyle>single</LookupStyle>"
    raise ValueError(f"unknown column kind {kind}")


def attribute(table: Table, column: Column) -> str:
    kind, mask, extra = kind_parts(table, column)
    level = "required" if column.required else "none"
    if kind == "primarykey":
        level = "systemrequired"
    return (
        f"<attribute PhysicalName={quoteattr(column.name)}>"
        f"<Type>{kind}</Type><Name>{column.name}</Name>"
        f"<LogicalName>{column.name}</LogicalName>"
        f"<RequiredLevel>{level}</RequiredLevel>"
        f"<DisplayMask>{mask}</DisplayMask><IsCustomField>1</IsCustomField>"
        f"{extra}{names(column.label)}</attribute>"
    )


def entity_xml(table: Table) -> str:
    views = "  <SavedQueries />\n" if table.views else ""
    label = quoteattr(table.label)
    attributes = "\n".join("        " + attribute(table, c) for c in table.columns)
    return (
        f"{HEAD}<Entity>\n"
        f"  <Name LocalizedName={label} OriginalName={label}>{table.name}</Name>\n"
        "  <EntityInfo>\n"
        f"    <entity Name={quoteattr(table.name)}>\n"
        "      <LocalizedNames>"
        f'<LocalizedName description={label} languagecode="1033" />'
        "</LocalizedNames>\n"
        "      <LocalizedCollectionNames>"
        f"<LocalizedCollectionName description={quoteattr(table.plural)} "
        'languagecode="1033" /></LocalizedCollectionNames>\n'
        "      <Descriptions>"
        f"<Description description={quoteattr(table.description)} "
        'languagecode="1033" /></Descriptions>\n'
        f"      <EntitySetName>{table.name}s</EntitySetName>\n"
        "      <OwnershipType>UserOwned</OwnershipType>\n"
        f"      <attributes>\n{attributes}\n      </attributes>\n"
        "    </entity>\n"
        "  </EntityInfo>\n"
        f"{views}</Entity>\n"
    )


def relation_xml(relation: Relation) -> str:
    return (
        f"  <EntityRelationship Name={quoteattr(relation.name)}>\n"
        "    <EntityRelationshipType>OneToMany</EntityRelationshipType>\n"
        "    <IsCustomizable>1</IsCustomizable>\n"
        f"    <ReferencingEntityName>{relation.many}</ReferencingEntityName>\n"
        f"    <ReferencedEntityName>{relation.one}</ReferencedEntityName>\n"
        f"    <ReferencingAttributeName>{relation.lookup}</ReferencingAttributeName>\n"
        f"    <ReferencedAttributeName>{relation.one}id</ReferencedAttributeName>\n"
        "    <CascadeDelete>Restrict</CascadeDelete>\n"
        "    <CascadeAssign>NoCascade</CascadeAssign>\n"
        "  </EntityRelationship>\n"
    )


def stubs_file() -> str:
    body = "".join(
        f"  <EntityRelationship Name={quoteattr(r.name)} />\n" for r in RELATIONS
    )
    return f"{HEAD}<EntityRelationships>\n{body}</EntityRelationships>\n"


def relations_file(one: str) -> str:
    body = "".join(relation_xml(r) for r in RELATIONS if r.one == one)
    return f"{HEAD}<EntityRelationships>\n{body}</EntityRelationships>\n"


def role_name(short: str) -> str:
    return f"Ledgerpower {short}"


def role_xml(short: str) -> str:
    rows = []
    for table, verbs in GRANTS[short].items():
        for verb in verbs:
            level = "Global" if verb == "Read" else "Local"
            rows.append(
                f'    <RolePrivilege name="prv{verb}{table}" level="{level}" />'
            )
    return (
        f'{HEAD}<Role id="{guid("role-" + short)}" name={quoteattr(role_name(short))}>\n'
        "  <IsInherited>0</IsInherited>\n"
        "  <RolePrivileges>\n" + "\n".join(rows) + "\n  </RolePrivileges>\n"
        "</Role>\n"
    )


def expected() -> dict[str, str]:
    files: dict[str, str] = {}
    for table in TABLES:
        files[f"Entities/{table.name}/Entity.xml"] = entity_xml(table)
    files["Other/Relationships.xml"] = stubs_file()
    for one in sorted({r.one for r in RELATIONS}):
        files[f"Other/Relationships/{one}.xml"] = relations_file(one)
    for short in GRANTS:
        files[f"Roles/{role_name(short)}.xml"] = role_xml(short)
    return files


def listed(root: Path) -> set[str]:
    found: set[str] = set()
    if (root / "Other" / "Relationships.xml").is_file():
        found.add("Other/Relationships.xml")
    for folder in ("Entities", "Roles", "Other/Relationships"):
        base = root / folder
        if not base.is_dir():
            continue
        for path in base.rglob("*.xml"):
            name = path.relative_to(root).as_posix()
            if folder != "Entities" or path.name == "Entity.xml":
                found.add(name)
    return found


def problems(root: Path) -> list[str]:
    want = expected()
    result = []
    for name, text in want.items():
        path = root / name
        if not path.is_file() or path.is_symlink():
            result.append(f"missing: {name}")
        elif path.read_text(encoding="utf-8") != text:
            result.append(f"differs: {name}")
    result += [f"extra: {name}" for name in sorted(listed(root) - want.keys())]
    return result


def write_file(root: Path, name: str, text: str) -> None:
    target = root / name
    folder = target.parent
    if target.is_symlink() or folder.is_symlink() or linked_parent(root, name):
        raise OSError(f"link not allowed: {name}")
    folder.mkdir(parents=True, exist_ok=True)
    temp = folder / (target.name + ".tmp")
    with open(temp, "x", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    os.replace(temp, target)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--root", type=Path, default=SOLUTION)
    args = parser.parse_args(argv)
    if args.check:
        found = problems(args.root)
        for line in found:
            print(line)
        return 1 if found else 0
    for name, text in expected().items():
        write_file(args.root, name, text)
    print(f"wrote {len(expected())} files")
    return 0


if __name__ == "__main__":
    sys.exit(run_cli(lambda: main()))
