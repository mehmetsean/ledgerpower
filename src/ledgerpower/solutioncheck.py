import os
import re
import stat
import sys
import xml.etree.ElementTree as ET
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path

from ledgerpower.money import MAX_CENTS, cents_to_amount
from ledgerpower.output import run_cli
from ledgerpower.pac import clean

MAX_BYTES = 2_000_000
NAME_PATTERN = re.compile(r"tzk_[a-z0-9_]+")
PRIVILEGE_PATTERN = re.compile(
    r"prv(Create|Read|Write|Delete|AppendTo|Append|Assign|Share)"
    r"(tzk_[a-z0-9_]+)"
)
LEVELS = ("Basic", "Local", "Deep", "Global")
ROLE_WORDS = ("clerk", "approver", "reader")
COLUMN_TYPES = (
    "primarykey",
    "nvarchar",
    "datetime",
    "money",
    "int",
    "picklist",
    "lookup",
)
CASCADE = "Restrict"
ASSIGN = "NoCascade"
OPTION_PATTERN = re.compile(r"[0-9]{1,10}")
MAX_OPTION = 2_147_483_647
LIMIT_CHARS = 40
INVOICE = "tzk_invoice"
APPROVAL = "tzk_approval"
PARSE_ERRORS = (ET.ParseError, ValueError, LookupError, RecursionError)
XML_MESSAGES = {
    "encoding": "XML is not UTF-8 text",
    "doctype": "a document type or entity is not allowed",
    "parse": "XML is not well formed",
}


@dataclass(frozen=True)
class Finding:
    file: str
    rule: str
    message: str


class ReadError(Exception):
    pass


class XmlRefused(Exception):
    def __init__(self, kind: str) -> None:
        super().__init__(kind)
        self.kind = kind


def parse_xml(data: bytes) -> ET.Element:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise XmlRefused("encoding") from None
    if "\x00" in text:
        raise XmlRefused("encoding")
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        raise XmlRefused("doctype")
    try:
        return ET.fromstring(text)
    except PARSE_ERRORS:
        raise XmlRefused("parse") from None


@dataclass
class Column:
    name: str
    kind: str
    primary_name: bool
    low: str = ""
    high: str = ""


@dataclass
class Table:
    name: str
    file: str
    columns: list[Column] = field(default_factory=list)
    optionsets: list[str] = field(default_factory=list)
    values: list[tuple[str, list[str]]] = field(default_factory=list)


@dataclass
class Relation:
    name: str
    file: str
    many: str
    one: str
    lookup: str
    key: str
    cascade: str
    assign: str


@dataclass
class Role:
    name: str
    file: str
    role_id: str
    privileges: list[tuple[str, str, str]] = field(default_factory=list)


def read_bytes(path: Path) -> bytes:
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        raise ReadError("cannot open the file (missing, a link or no access)") from None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ReadError("not a regular file")
        chunks: list[bytes] = []
        total = 0
        while total <= MAX_BYTES:
            part = os.read(fd, MAX_BYTES + 1 - total)
            if not part:
                break
            chunks.append(part)
            total += len(part)
    except OSError:
        raise ReadError("cannot read the file") from None
    finally:
        os.close(fd)
    if total > MAX_BYTES:
        raise ReadError(f"file is larger than {MAX_BYTES} bytes")
    return b"".join(chunks)


def list_folder(folder: Path) -> list[os.DirEntry[str]]:
    try:
        with os.scandir(folder) as entries:
            return sorted(entries, key=lambda e: e.name)
    except OSError:
        return []


def finder_file(path: os.PathLike[str]) -> bool:
    name = os.path.basename(path)
    if name != ".DS_Store":
        return False
    return os.path.isfile(path) and not os.path.islink(path)


def finder_names(folder: str, names: list[str]) -> list[str]:
    return [n for n in names if finder_file(Path(folder) / n)]


class Checker:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.findings: list[Finding] = []
        self.tables: list[Table] = []
        self.relations: list[Relation] = []
        self.stubs: list[tuple[str, str]] = []
        self.roles: list[Role] = []
        self.apps: list[tuple[str, list[str], list[str]]] = []

    def add(self, file: str, rule: str, message: str) -> None:
        self.findings.append(Finding(clean(file), rule, message))

    def load(self, name: str) -> ET.Element | None:
        try:
            data = read_bytes(self.root / name)
        except ReadError as error:
            self.add(name, "file", str(error))
            return None
        try:
            return parse_xml(data)
        except XmlRefused as error:
            self.add(name, "xml-parse", XML_MESSAGES[error.kind])
            return None

    def folder_files(self, folder: str, leaf: str | None) -> list[str]:
        names = []
        for entry in list_folder(self.root / folder):
            if leaf is not None:
                if entry.is_dir(follow_symlinks=False):
                    names.append(f"{folder}/{entry.name}/{leaf}")
                elif entry.is_symlink():
                    self.add(f"{folder}/{entry.name}", "file", "link not allowed")
            elif entry.name.endswith(".xml"):
                names.append(f"{folder}/{entry.name}")
        return names

    def read_tables(self) -> None:
        for name in self.folder_files("Entities", "Entity.xml"):
            root = self.load(name)
            if root is None:
                continue
            table = parse_table(root, name)
            if table is None:
                self.add(name, "xml-shape", "Entity name or attributes are missing")
            else:
                self.tables.append(table)

    def read_relations(self) -> None:
        stubs = self.load("Other/Relationships.xml")
        if stubs is not None:
            for item in stubs.findall("EntityRelationship"):
                self.stubs.append(("Other/Relationships.xml", item.get("Name", "")))
        for name in self.folder_files("Other/Relationships", None):
            root = self.load(name)
            if root is None:
                continue
            for item in root.findall("EntityRelationship"):
                self.relations.append(
                    Relation(
                        item.get("Name", ""),
                        name,
                        text(item, "ReferencingEntityName"),
                        text(item, "ReferencedEntityName"),
                        text(item, "ReferencingAttributeName"),
                        text(item, "ReferencedAttributeName"),
                        text(item, "CascadeDelete"),
                        text(item, "CascadeAssign"),
                    )
                )

    def read_roles(self) -> None:
        for name in self.folder_files("Roles", None):
            root = self.load(name)
            if root is None:
                continue
            role_name = (root.get("name") or "").strip()
            if root.tag != "Role" or not role_name:
                self.add(name, "xml-shape", "Role name is missing")
                continue
            role = Role(role_name, name, (root.get("id") or "").strip().lower())
            for item in root.findall("RolePrivileges/RolePrivilege"):
                role.privileges.append(
                    (item.get("name", ""), item.get("level", ""), name)
                )
            self.roles.append(role)

    def read_apps(self) -> None:
        for name in self.folder_files("AppModules", "AppModule.xml"):
            root = self.load(name)
            if root is None:
                continue
            if root.tag != "AppModule":
                self.add(name, "xml-shape", "AppModule root is missing")
                continue
            parts = root.findall("AppModuleComponents/AppModuleComponent")
            tables = [p.get("schemaName", "") for p in parts if p.get("type") == "1"]
            maps = root.findall("AppModuleRoleMaps/Role")
            ids = [(r.get("id") or "").strip().lower() for r in maps]
            self.apps.append((name, tables, ids))

    def check_names(self) -> None:
        seen: dict[str, str] = {}
        for table in self.tables:
            self.check_name(table.file, "table", table.name, seen)
            inner: dict[str, str] = {}
            for column in table.columns:
                self.check_name(table.file, "column", column.name, inner)
            for optionset in table.optionsets:
                self.check_name(table.file, "choice", optionset, seen)
        for relation in self.relations:
            self.check_name(relation.file, "relationship", relation.name, seen)
        names: dict[str, str] = {}
        ids: set[str] = set()
        for role in self.roles:
            if role.name.lower() in names:
                self.add(role.file, "name-unique", f"role {clean(role.name)} repeats")
            names[role.name.lower()] = role.file
            if not role.role_id:
                self.add(role.file, "role-id", f"role {clean(role.name)} has no id")
            elif role.role_id in ids:
                self.add(
                    role.file,
                    "role-id",
                    f"role {clean(role.name)} repeats the id {clean(role.role_id)}",
                )
            ids.add(role.role_id)

    def check_name(self, file: str, what: str, name: str, seen: dict[str, str]) -> None:
        if NAME_PATTERN.fullmatch(name) is None:
            self.add(
                file,
                "name-prefix",
                f"{what} name {clean(name)} is not tzk_ plus a-z, 0-9 or _",
            )
        if name in seen:
            self.add(file, "name-unique", f"{what} name {clean(name)} repeats")
        seen[name] = file

    def check_columns(self) -> None:
        for table in self.tables:
            for column in table.columns:
                if column.kind not in COLUMN_TYPES:
                    self.add(
                        table.file,
                        "column-type",
                        f"column {clean(column.name)} has unknown type {clean(column.kind)}",
                    )
            for column in table.columns:
                self.check_limits(table, column)
            for optionset, values in table.values:
                self.check_options(table, optionset, values)

    def check_options(self, table: Table, optionset: str, values: list[str]) -> None:
        numbers: list[int] = []
        for value in values:
            text_value = value.strip()
            number = int(text_value) if OPTION_PATTERN.fullmatch(text_value) else -1
            if number < 0 or number > MAX_OPTION:
                self.add(
                    table.file,
                    "option-value",
                    f"choice {clean(optionset)} has option value {clean(value)} "
                    "that is not a whole number from 0 to 2147483647",
                )
            else:
                numbers.append(number)
        if len(set(numbers)) != len(numbers):
            self.add(
                table.file,
                "option-value",
                f"choice {clean(optionset)} repeats an option value",
            )

    def check_limits(self, table: Table, column: Column) -> None:
        if column.kind == "money":
            high = cents_to_amount(MAX_CENTS)
        elif column.kind == "int" and column.name.endswith("cents"):
            high = Decimal(MAX_CENTS)
        else:
            return
        if not same_number(column.low, Decimal(0)) or not same_number(
            column.high, high
        ):
            self.add(
                table.file,
                "money-limit",
                f"column {clean(column.name)} needs the limits 0 and {high}, "
                f"not {clean(column.low)} and {clean(column.high)}",
            )

    def check_apps(self) -> None:
        known = {t.name for t in self.tables}
        role_ids = {r.role_id for r in self.roles}
        for file, tables, ids in self.apps:
            for table in tables:
                if table not in known:
                    self.add(
                        file,
                        "app-component",
                        f"app names table {clean(table)} that is not in the solution",
                    )
            for table in sorted(known - set(tables)):
                self.add(
                    file,
                    "app-component",
                    f"app does not name table {clean(table)}",
                )
            for role_id in sorted(set(ids) - role_ids):
                self.add(
                    file, "app-role", f"app maps role id {clean(role_id)} with no role"
                )
            for role in self.roles:
                if role.role_id not in ids:
                    self.add(
                        file,
                        "app-role",
                        f"app does not map role {clean(role.name)}",
                    )

    def check_primary_names(self) -> None:
        for table in self.tables:
            marked = [c for c in table.columns if c.primary_name]
            if len(marked) != 1 or marked[0].kind != "nvarchar":
                self.add(
                    table.file,
                    "primary-name",
                    f"table {clean(table.name)} needs exactly one text primary name column",
                )

    def check_lookups(self) -> None:
        known = {t.name for t in self.tables}
        for table in self.tables:
            for column in table.columns:
                if column.kind != "lookup":
                    continue
                targets = [
                    r.one
                    for r in self.relations
                    if r.many == table.name and r.lookup == column.name
                ]
                if not targets:
                    self.add(
                        table.file,
                        "lookup-target",
                        f"lookup {clean(column.name)} has no relationship",
                    )
                elif not any(t in known for t in targets):
                    self.add(
                        table.file,
                        "lookup-target",
                        f"lookup {clean(column.name)} points outside the solution",
                    )

    def check_relations(self) -> None:
        by_name = {t.name: t for t in self.tables}
        for relation in self.relations:
            label = clean(relation.name)
            for what, value in (
                ("referencing table", relation.many),
                ("referenced table", relation.one),
                ("referencing column", relation.lookup),
                ("referenced column", relation.key),
            ):
                if not value:
                    self.add(
                        relation.file,
                        "relationship-ends",
                        f"relationship {label} has no {what}",
                    )
            self.check_end(relation, by_name, relation.many, relation.lookup, "lookup")
            self.check_end(relation, by_name, relation.one, relation.key, "primarykey")
            if relation.cascade != CASCADE:
                self.add(
                    relation.file,
                    "relationship-cascade",
                    f"relationship {label} has cascade delete "
                    f"{clean(relation.cascade)}, not {CASCADE}",
                )
            if relation.assign != ASSIGN:
                self.add(
                    relation.file,
                    "relationship-cascade",
                    f"relationship {label} has cascade assign "
                    f"{clean(relation.assign)}, not {ASSIGN}",
                )
        defined = {r.name for r in self.relations}
        listed = {n for _, n in self.stubs}
        for file, name in self.stubs:
            if name not in defined:
                self.add(
                    file,
                    "relationship-ends",
                    f"relationship {clean(name)} is listed but not defined",
                )
        for relation in self.relations:
            if relation.name not in listed:
                self.add(
                    relation.file,
                    "relationship-ends",
                    f"relationship {clean(relation.name)} is not listed in Relationships.xml",
                )

    def check_end(
        self,
        relation: Relation,
        by_name: dict[str, Table],
        table_name: str,
        column_name: str,
        kind: str,
    ) -> None:
        if not table_name or not column_name:
            return
        table = by_name.get(table_name)
        label = clean(relation.name)
        if table is None:
            self.add(
                relation.file,
                "relationship-ends",
                f"relationship {label} names table {clean(table_name)} that is not in the solution",
            )
        elif not any(c.name == column_name and c.kind == kind for c in table.columns):
            self.add(
                relation.file,
                "relationship-ends",
                f"relationship {label} names {kind} column {clean(column_name)} that table {clean(table_name)} lacks",
            )

    def check_roles(self) -> None:
        known = {t.name for t in self.tables}
        found = set()
        for role in self.roles:
            word = role.name.split()[-1].lower()
            found.add(word)
            if word not in ROLE_WORDS:
                self.add(
                    role.file,
                    "role-kind",
                    f"role {clean(role.name)} is not named for clerk, approver or reader",
                )
            touched: set[str] = set()
            repeated: set[str] = set()
            for name, level, file in role.privileges:
                match = PRIVILEGE_PATTERN.fullmatch(name)
                if match is None or match.group(2) not in known or level not in LEVELS:
                    self.add(
                        file,
                        "role-privilege",
                        f"privilege {clean(name)} at level {clean(level)} is not valid",
                    )
                    continue
                verb, table = match.group(1), match.group(2)
                if name in repeated:
                    self.add(file, "role-privilege", f"privilege {clean(name)} repeats")
                repeated.add(name)
                touched.add(table)
                self.check_privilege(role, word, verb, table, level)
            for table in sorted(known - touched):
                self.add(
                    role.file,
                    "role-table-missing",
                    f"role {clean(role.name)} has no privilege on {clean(table)}",
                )
        for word in ROLE_WORDS:
            if word not in found:
                self.add("Roles", "role-missing", f"no role named for {word}")

    def check_privilege(
        self, role: Role, word: str, verb: str, table: str, level: str
    ) -> None:
        who = clean(role.name)
        if verb == "Delete":
            self.add(
                role.file, "role-delete", f"role {who} can delete {table} at {level}"
            )
        if word == "clerk" and table == APPROVAL and verb != "Read":
            self.add(
                role.file, "role-approval-write", f"role {who} has {verb} on {table}"
            )
        if word == "approver" and table == INVOICE and verb == "Create":
            self.add(role.file, "role-invoice-create", f"role {who} can create {table}")
        if word == "reader" and verb != "Read":
            self.add(
                role.file, "role-reader-write", f"role {who} has {verb} on {table}"
            )


def same_number(value: str, expected: Decimal) -> bool:
    if not value or len(value) > LIMIT_CHARS:
        return False
    try:
        return Decimal(value) == expected
    except InvalidOperation:
        return False


def text(parent: ET.Element, tag: str) -> str:
    return (parent.findtext(tag) or "").strip()


def parse_table(root: ET.Element, file: str) -> Table | None:
    name = text(root, "Name")
    entity = root.find("EntityInfo/entity")
    if root.tag != "Entity" or not name or entity is None:
        return None
    table = Table(name, file)
    for item in entity.findall("attributes/attribute"):
        mask = text(item, "DisplayMask").split("|")
        table.columns.append(
            Column(
                text(item, "Name"),
                text(item, "Type"),
                "PrimaryName" in mask,
                text(item, "MinValue"),
                text(item, "MaxValue"),
            )
        )
        for optionset in item.findall("optionset"):
            table.optionsets.append(optionset.get("Name", ""))
            values = [o.get("value", "") for o in optionset.findall("options/option")]
            table.values.append((optionset.get("Name", ""), values))
    return table


def check_solution(root: Path) -> list[Finding]:
    checker = Checker(root)
    try:
        if not root.is_dir() or root.is_symlink():
            return [Finding("", "root", "solution folder not found or a link")]
        checker.read_tables()
        checker.read_relations()
        checker.read_roles()
        checker.read_apps()
        checker.check_names()
        checker.check_columns()
        checker.check_primary_names()
        checker.check_lookups()
        checker.check_relations()
        checker.check_roles()
        checker.check_apps()
    except OSError:
        checker.add("", "file", "folder could not be read")
    return checker.findings


def main(argv: Sequence[str]) -> int:
    if len(argv) != 1:
        print("usage: python -m ledgerpower.solutioncheck <solution/src folder>")
        return 2
    findings = check_solution(Path(argv[0]))
    for item in findings:
        print(f"{item.file}: {item.rule}: {item.message}")
    if findings:
        return 1
    print("solution check ok")
    return 0


if __name__ == "__main__":
    sys.exit(run_cli(lambda: main(sys.argv[1:])))
