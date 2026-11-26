import os
import sys
import xml.etree.ElementTree as ET
from collections.abc import Mapping, Sequence
from pathlib import Path

from ledgerpower.flowcheck import read_flow
from ledgerpower.output import run_cli
from ledgerpower.pac import clean
from ledgerpower.solutioncheck import (
    Finding,
    ReadError,
    XmlRefused,
    finder_file,
    parse_xml,
    read_bytes,
)

VARIABLES = "EnvironmentVariables"
REFERENCES = "ConnectionReferences"
SECTIONS = {
    VARIABLES: ("SchemaName", "variable", ("SchemaName", "Value")),
    REFERENCES: (
        "LogicalName",
        "connection reference",
        ("LogicalName", "ConnectionId", "ConnectorId"),
    ),
}
FOLDER = "environmentvariabledefinitions"
DEFINITION = "environmentvariabledefinition"
CUSTOM = "Other/Customizations.xml"
READ_RULES = {
    "flow-file": "settings-file",
    "flow-json": "settings-json",
    "flow-shape": "settings-shape",
}


class SettingsError(Exception):
    pass


def read_element(root: Path, name: str) -> ET.Element:
    try:
        return parse_xml(read_bytes(root / name))
    except (ReadError, XmlRefused):
        raise SettingsError(f"cannot read {clean(name, 200)}") from None


def variable_names(root: Path) -> list[str]:
    folder = root / FOLDER
    try:
        with os.scandir(folder) as scan:
            entries = sorted(scan, key=lambda e: e.name)
        folders = [
            (e.name, e.is_dir(follow_symlinks=False))
            for e in entries
            if not finder_file(e)
        ]
    except FileNotFoundError:
        return []
    except OSError:
        raise SettingsError(f"cannot read the folder {FOLDER}") from None
    names: list[str] = []
    for name, is_folder in folders:
        if not is_folder:
            raise SettingsError(f"{FOLDER}/{clean(name)} is not a folder")
        element = read_element(root, f"{FOLDER}/{name}/{DEFINITION}.xml")
        if element.tag != DEFINITION or element.get("schemaname") != name:
            message = f"variable folder {clean(name)} has no matching definition"
            raise SettingsError(message)
        names.append(name)
    return names


def connection_references(root: Path) -> dict[str, str]:
    element = read_element(root, CUSTOM)
    if element.tag != "ImportExportXml":
        raise SettingsError(f"{CUSTOM} has another root element")
    found: dict[str, str] = {}
    seen: set[str] = set()
    for item in element.findall("connectionreferences/connectionreference"):
        name = item.get("connectionreferencelogicalname", "")
        connector = item.findtext("connectorid", "")
        if not name.strip() or not connector.strip():
            message = "a connection reference has no name or no connector"
            raise SettingsError(message)
        if name.casefold() in seen:
            message = f"connection reference {clean(name.lower())} repeats"
            raise SettingsError(message)
        seen.add(name.casefold())
        found[name] = connector
    return found


def read_solution(root: Path) -> dict[str, dict[str, str]]:
    try:
        if root.is_symlink() or not root.is_dir():
            raise SettingsError("solution folder not found or a link")
        for part in ("Other", FOLDER):
            if (root / part).is_symlink():
                raise SettingsError(f"{part} is a link")
        references = connection_references(root)
        variables = dict.fromkeys(variable_names(root), "")
    except OSError:
        raise SettingsError("the solution folder cannot be read") from None
    return {VARIABLES: variables, REFERENCES: references}


def build_settings(solution_root: Path) -> dict[str, object]:
    found = read_solution(solution_root)
    return {
        VARIABLES: [{"SchemaName": n, "Value": ""} for n in sorted(found[VARIABLES])],
        REFERENCES: [
            {"LogicalName": name, "ConnectionId": "", "ConnectorId": connector}
            for name, connector in sorted(found[REFERENCES].items())
        ],
    }


class SettingsChecker:
    def __init__(self) -> None:
        self.findings: list[Finding] = []

    def add(self, rule: str, message: str) -> None:
        self.findings.append(Finding("settings", rule, message))

    def section(
        self, settings: Mapping[str, object], key: str, wanted: dict[str, str] | None
    ) -> None:
        name_key, kind, keys = SECTIONS[key]
        entries = settings.get(key)
        if not isinstance(entries, list):
            self.add("settings-shape", f"{key} is not a list")
            entries = []
        seen: set[str] = set()
        present: set[str] = set()
        for number, entry in enumerate(entries, start=1):
            fine = (
                isinstance(entry, dict)
                and set(entry) == set(keys)
                and all(isinstance(v, str) for v in entry.values())
            )
            if not fine:
                self.add("settings-shape", f"entry {number} of {key} has a bad shape")
            name = entry.get(name_key) if isinstance(entry, dict) else None
            if not isinstance(name, str):
                continue
            present.add(name)
            if name.casefold() in seen:
                message = f"{kind} {clean(name)} appears more than once"
                self.add("settings-repeat", message)
            seen.add(name.casefold())
            if wanted is not None and name not in wanted:
                message = f"{kind} {clean(name)} is not in the solution"
                self.add("settings-extra", message)
            if fine:
                self.entry(clean(name), entry, (wanted or {}).get(name))
        for name in wanted or {}:
            if name not in present:
                message = f"{kind} {clean(name)} is not in the file"
                self.add("settings-missing", message)

    def entry(self, name: str, entry: dict[str, str], connector: str | None) -> None:
        if entry.get("Value"):
            self.add("settings-value", f"{name} has a value")
        if entry.get("ConnectionId"):
            self.add("settings-connection-id", f"{name} has a connection id")
        if connector and entry["ConnectorId"] != connector:
            message = f"{name} has another connector than the solution"
            self.add("settings-connector", message)


def check_settings(
    settings: Mapping[str, object], solution_root: Path
) -> list[Finding]:
    checker = SettingsChecker()
    found: dict[str, dict[str, str]] | None = None
    try:
        found = read_solution(solution_root)
    except SettingsError as error:
        checker.findings.append(Finding("solution", "settings-solution", str(error)))
    if not isinstance(settings, Mapping):
        checker.add("settings-shape", "the settings are not an object")
        return checker.findings
    if set(settings) != set(SECTIONS):
        names = " and ".join(SECTIONS)
        checker.add("settings-shape", f"the top level needs exactly the keys {names}")
    for key in SECTIONS:
        checker.section(settings, key, None if found is None else found[key])
    return checker.findings


def check_settings_file(path: Path, solution_root: Path) -> list[Finding]:
    name = clean(path.name)
    doc = read_flow(path)
    if isinstance(doc, tuple):
        return [Finding(name, READ_RULES[doc[0]], doc[1])]
    return [
        Finding(name, f.rule, f.message) if f.file == "settings" else f
        for f in check_settings(doc, solution_root)
    ]


def main(argv: Sequence[str]) -> int:
    if len(argv) != 2:
        print("usage: python -m ledgerpower.settings <settings file> <solution/src>")
        return 2
    findings = check_settings_file(Path(argv[0]), Path(argv[1]))
    for item in findings:
        print(f"{item.file}: {item.rule}: {item.message}")
    if findings:
        return 1
    print("settings check ok")
    return 0


if __name__ == "__main__":
    sys.exit(run_cli(lambda: main(sys.argv[1:])))
