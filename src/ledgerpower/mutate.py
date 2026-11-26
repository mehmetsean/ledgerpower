import json
import random
import re
import shutil
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SOURCE = "solution/src"
SETTINGS = "solution/deployment-settings.json"
COPIED = (SOURCE, SETTINGS, "connector")
SWAGGER = "connector/apiDefinition.swagger.json"
ARTICLES = (
    "https://learn.microsoft.com/troubleshoot/power-platform/dataverse/"
    "working-with-solutions/"
)
EDIT_ERRORS = (
    OSError,
    ValueError,
    LookupError,
    TypeError,
    AttributeError,
    RecursionError,
)


@dataclass(frozen=True)
class Planted:
    name: str
    group: str
    description: str
    file: str
    folder: Path
    expected: str
    source: str


class MutateError(Exception):
    pass


class Copy:
    def __init__(self, folder: Path, rng: random.Random) -> None:
        self.folder = folder
        self.rng = rng

    def pick(self, pattern: str) -> str:
        found = sorted(self.folder.glob(pattern))
        return self.rng.choice(found).relative_to(self.folder).as_posix()

    def flow(self) -> str:
        return self.pick(f"{SOURCE}/Workflows/*.json")

    def replace(
        self, name: str, pattern: str, change: Callable[[re.Match[str]], str]
    ) -> str:
        path = self.folder / name
        text = path.read_bytes().decode("utf-8")
        found = self.rng.choice(list(re.finditer(pattern, text)))
        new = text[: found.start()] + change(found) + text[found.end() :]
        path.write_bytes(new.encode("utf-8"))
        return " ".join(found.group(0).split())[:60]

    def edit_json(self, name: str, change: Callable[[Any], str]) -> str:
        path = self.folder / name
        data = json.loads(path.read_bytes().decode("utf-8"))
        what = change(data)
        path.write_bytes((json.dumps(data, indent=2) + "\n").encode("utf-8"))
        return what


Edit = Callable[[Copy], tuple[str, str]]


def broken_role(copy: Copy) -> tuple[str, str]:
    name = copy.pick(f"{SOURCE}/Roles/*.xml")
    copy.replace(name, r"</RolePrivileges>", lambda m: "")
    return name, "a closing tag is removed"


def broken_flow(copy: Copy) -> tuple[str, str]:
    name = copy.flow()
    copy.replace(name, r"\}\s*$", lambda m: "")
    return name, "the last brace is removed"


def column_prefix(copy: Copy) -> tuple[str, str]:
    name = copy.pick(f"{SOURCE}/Entities/*/Entity.xml")
    what = copy.replace(
        name,
        r"<Name>tzk_(?!name<)[a-z]+</Name>",
        lambda m: m.group(0).replace("tzk_", ""),
    )
    return name, f"the prefix is removed from {what}"


def add_privilege(copy: Copy, role: str, privilege: str) -> tuple[str, str]:
    name = f"{SOURCE}/Roles/Ledgerpower {role}.xml"
    line = f'<RolePrivilege name="{privilege}" level="Local" />'
    copy.replace(name, r"</RolePrivileges>", lambda m: line + m.group(0))
    return name, f"{privilege} is added to the {role.lower()} role"


def table_names(copy: Copy) -> list[str]:
    return sorted(p.name for p in (copy.folder / SOURCE / "Entities").iterdir())


def role_delete(copy: Copy) -> tuple[str, str]:
    role = copy.rng.choice(["Approver", "Clerk", "Reader"])
    return add_privilege(copy, role, "prvDelete" + copy.rng.choice(table_names(copy)))


def clerk_approval(copy: Copy) -> tuple[str, str]:
    return add_privilege(copy, "Clerk", "prvWritetzk_approval")


def reader_write(copy: Copy) -> tuple[str, str]:
    table = copy.rng.choice(table_names(copy))
    return add_privilege(copy, "Reader", "prvWrite" + table)


def lookup_target(copy: Copy) -> tuple[str, str]:
    name = copy.pick(f"{SOURCE}/Other/Relationships/*.xml")
    tag = "ReferencedEntityName"
    what = copy.replace(
        name,
        rf"<{tag}>[a-z_]+</{tag}>",
        lambda m: f"<{tag}>tzk_ghost</{tag}>",
    )
    return name, f"{what} now names tzk_ghost"


def money_limit(copy: Copy) -> tuple[str, str]:
    name = f"{SOURCE}/Entities/tzk_invoice/Entity.xml"
    what = copy.replace(
        name,
        r"<MaxValue>(21474836\.47|2147483647)</MaxValue>",
        lambda m: "<MaxValue>1000000000000</MaxValue>",
    )
    return name, f"{what} is raised"


def cascade_delete(copy: Copy) -> tuple[str, str]:
    name = copy.pick(f"{SOURCE}/Other/Relationships/*.xml")
    copy.replace(
        name,
        r"<CascadeDelete>Restrict</CascadeDelete>",
        lambda m: "<CascadeDelete>Cascade</CascadeDelete>",
    )
    return name, "delete now cascades"


def app_table(copy: Copy) -> tuple[str, str]:
    name = f"{SOURCE}/AppModules/tzk_ledgerpower/AppModule.xml"
    what = copy.replace(
        name,
        r'<AppModuleComponent type="1" schemaName="[a-z_]+" />',
        lambda m: "",
    )
    return name, f"removed {what}"


def actions_of(flow: Any) -> dict[str, Any]:
    found = flow["properties"]["definition"]["actions"]
    if not isinstance(found, dict):
        raise TypeError("actions")
    return found


def run_after(copy: Copy) -> tuple[str, str]:
    name = copy.flow()

    def change(flow: Any) -> str:
        actions = actions_of(flow)
        step = copy.rng.choice([n for n, a in actions.items() if a["runAfter"]])
        after = actions[step]["runAfter"]
        target = copy.rng.choice(list(after))
        after[target + "_old"] = after.pop(target)
        return f"{step} runs after a step that does not exist"

    return name, copy.edit_json(name, change)


def connection_reference(copy: Copy) -> tuple[str, str]:
    name = f"{SOURCE}/Other/Customizations.xml"
    what = copy.replace(
        name,
        r"(?s)<connectionreference "
        r"connectionreferencelogicalname=.*?</connectionreference>",
        lambda m: "",
    )
    return name, f"removed {what}"


def flow_column(copy: Copy) -> tuple[str, str]:
    name = copy.flow()
    what = copy.replace(name, r'"item/tzk_[a-z]+(?=")', lambda m: m.group(0) + "_old")
    return name, f"an unknown column after {what}"


def approval_path(copy: Copy) -> tuple[str, str]:
    name = copy.flow()

    def change(flow: Any) -> str:
        for step in actions_of(flow).values():
            if "Wait_for_approval" in step["runAfter"]:
                step["runAfter"]["Wait_for_approval"] = ["Succeeded"]
        return "no step runs after a failed or timed out approval"

    return name, copy.edit_json(name, change)


def flow_email(copy: Copy) -> tuple[str, str]:
    name = copy.flow()
    copy.replace(
        name,
        r'(?<="@parameters\(\'Approver email \(tzk_approveremail\)\'\))(?=")',
        lambda m: " someone@example.invalid",
    )
    return name, "a literal email address is added"


def variable_definition(copy: Copy) -> tuple[str, str]:
    name = copy.pick(f"{SOURCE}/environmentvariabledefinitions/*/*.xml")
    (copy.folder / name).unlink()
    return name, "a variable definition file is removed"


def summary(copy: Copy) -> tuple[str, str]:
    what = copy.replace(SWAGGER, r',\s*"x-ms-summary": "[^"]*"', lambda m: "")
    return SWAGGER, f"removed {what.lstrip(', ')}"


def operation_id(copy: Copy) -> tuple[str, str]:
    def change(doc: Any) -> str:
        steps = [item["get"] for item in doc["paths"].values()]
        first, second = copy.rng.sample(steps, 2)
        second["operationId"] = first["operationId"]
        return f"the id {first['operationId']} is used twice"

    return SWAGGER, copy.edit_json(SWAGGER, change)


def swagger_version(copy: Copy) -> tuple[str, str]:
    copy.replace(SWAGGER, r'"swagger": "2\.0"', lambda m: '"swagger": "3.0"')
    return SWAGGER, "swagger says 3.0"


def setting_missing(copy: Copy) -> tuple[str, str]:
    def change(doc: Any) -> str:
        key = copy.rng.choice(sorted(doc))
        doc[key].pop(copy.rng.randrange(len(doc[key])))
        return f"one entry of {key} is removed"

    return SETTINGS, copy.edit_json(SETTINGS, change)


def connection_id(copy: Copy) -> tuple[str, str]:
    def change(doc: Any) -> str:
        entry = copy.rng.choice(doc["ConnectionReferences"])
        entry["ConnectionId"] = "filled-in-by-mistake"
        return f"{entry['LogicalName']} gets a connection id"

    return SETTINGS, copy.edit_json(SETTINGS, change)


def setting_extra(copy: Copy) -> tuple[str, str]:
    def change(doc: Any) -> str:
        entry = {"SchemaName": "tzk_leftover", "Value": ""}
        doc["EnvironmentVariables"].append(entry)
        return "a variable that the solution lacks is listed"

    return SETTINGS, copy.edit_json(SETTINGS, change)


def primary_name(copy: Copy) -> tuple[str, str]:
    name = copy.pick(f"{SOURCE}/Entities/*/Entity.xml")
    copy.replace(
        name, r'<attribute PhysicalName="tzk_name">.*?</attribute>', lambda m: ""
    )
    return name, "the primary name column is removed"


def outside_schema(copy: Copy) -> tuple[str, str]:
    name = copy.pick(f"{SOURCE}/Entities/*/Entity.xml")
    copy.replace(name, r"</entity>", lambda m: "<tzk_unknown />" + m.group(0))
    return name, "an element that we made up is added to a table"


def column_type(copy: Copy) -> tuple[str, str]:
    name = f"{SOURCE}/Entities/tzk_vendor/Entity.xml"
    what = copy.replace(
        name,
        r'(?<=PhysicalName="tzk_category"><Type>)nvarchar(?=</Type>)',
        lambda m: "datetime",
    )
    return name, f"the vendor category changes from {what} to datetime"


def site_map(copy: Copy) -> tuple[str, str]:
    name = f"{SOURCE}/AppModuleSiteMaps/tzk_ledgerpower/AppModuleSiteMap.xml"
    what = copy.replace(name, r'Entity="tzk_[a-z]+"', lambda m: 'Entity="tzk_ghost"')
    return name, f"{what} now names tzk_ghost"


RULE_EDITS: tuple[tuple[str, str, Edit], ...] = (
    ("broken-role-xml", "xml-parse", broken_role),
    ("broken-flow-json", "flow-json", broken_flow),
    ("column-without-prefix", "name-prefix", column_prefix),
    ("role-with-delete", "role-delete", role_delete),
    ("clerk-writes-approval", "role-approval-write", clerk_approval),
    ("reader-writes", "role-reader-write", reader_write),
    ("lookup-to-unknown-table", "lookup-target", lookup_target),
    ("money-limit-changed", "money-limit", money_limit),
    ("cascade-delete", "relationship-cascade", cascade_delete),
    ("app-without-table", "app-component", app_table),
    ("dangling-run-after", "flow-run-after", run_after),
    ("missing-connection-reference", "flow-connection", connection_reference),
    ("unknown-flow-column", "flow-column", flow_column),
    ("approval-without-failure-path", "flow-approval", approval_path),
    ("literal-email-in-flow", "flow-literal", flow_email),
    ("missing-variable-definition", "flow-environment", variable_definition),
    ("missing-x-ms-summary", "x-ms-summary", summary),
    ("repeated-operation-id", "operation-id", operation_id),
    ("swagger-version-3", "swagger-version", swagger_version),
    ("setting-missing", "settings-missing", setting_missing),
    ("connection-id-filled", "settings-connection-id", connection_id),
    ("setting-extra", "settings-extra", setting_extra),
)
DOCUMENTED_EDITS: tuple[tuple[str, str, Edit], ...] = (
    ("primary-name-column-removed", "primaryname-attribute-not-found", primary_name),
    (
        "element-outside-the-schema",
        "this-solution-package-cannot-be-imported",
        outside_schema,
    ),
    (
        "column-type-changed",
        "the-import-of-solution-failed-error-when-importing-solution",
        column_type,
    ),
    (
        "site-map-names-unknown-table",
        "missing-dependency-on-solution-import",
        site_map,
    ),
)


def copy_parts(root: Path, target: Path) -> None:
    try:
        for item in COPIED:
            start = root / item
            inside = [start, *start.rglob("*")]
            if any(p.is_symlink() for p in inside):
                raise OSError("link")
            (target / item).parent.mkdir(parents=True, exist_ok=True)
            if start.is_dir():
                shutil.copytree(start, target / item)
            else:
                shutil.copyfile(start, target / item)
    except (OSError, shutil.Error):
        raise MutateError("cannot copy the folder to plant defects in") from None


def plant(root: Path, seed: int) -> list[Planted]:
    base = Path(tempfile.mkdtemp(prefix="planted-"))
    planted: list[Planted] = []
    rows = [(n, "rule", rule, "", edit) for n, rule, edit in RULE_EDITS]
    rows += [
        (n, "documented", "", ARTICLES + page, edit)
        for n, page, edit in DOCUMENTED_EDITS
    ]
    try:
        for name, group, expected, source, edit in rows:
            folder = base / name
            copy_parts(root, folder)
            try:
                file, what = edit(Copy(folder, random.Random(f"{seed}:{name}")))
            except EDIT_ERRORS:
                message = f"{name}: nothing to change in the folder"
                raise MutateError(message) from None
            planted.append(Planted(name, group, what, file, folder, expected, source))
    except BaseException:
        shutil.rmtree(base, ignore_errors=True)
        raise
    return planted
