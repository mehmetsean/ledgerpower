import sys
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Sequence
from pathlib import Path

from ledgerpower.pac import clean

MAX_ENTRY_BYTES = 5_000_000
PARSE_ERRORS = (ET.ParseError, ValueError, LookupError, RecursionError)


class ZipCheckError(Exception):
    pass


def read_entry(archive: zipfile.ZipFile, name: str) -> bytes:
    try:
        info = archive.getinfo(name)
    except KeyError:
        raise ZipCheckError(f"entry {name} is missing") from None
    if info.file_size > MAX_ENTRY_BYTES:
        raise ZipCheckError(f"entry {name} is larger than {MAX_ENTRY_BYTES} bytes")
    try:
        data = archive.read(info)
    except (zipfile.BadZipFile, OSError, RuntimeError, EOFError):
        raise ZipCheckError(f"entry {name} cannot be read") from None
    return data


def read_xml(archive: zipfile.ZipFile, name: str) -> ET.Element:
    data = read_entry(archive, name)
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise ZipCheckError(f"entry {name} has a document type")
    try:
        return ET.fromstring(data)
    except PARSE_ERRORS:
        raise ZipCheckError(f"entry {name} is not well formed XML") from None


def source_tables(source: Path) -> list[str]:
    return sorted(p.parent.name for p in (source / "Entities").glob("*/Entity.xml"))


def source_roles(source: Path) -> list[str]:
    names = []
    for path in (source / "Roles").glob("*.xml"):
        try:
            names.append(ET.fromstring(path.read_bytes()).get("name", ""))
        except (OSError, *PARSE_ERRORS):
            raise ZipCheckError("a role file in the source cannot be read") from None
    return sorted(names)


def control_name(manifest: Path, prefix: str) -> str:
    try:
        node = ET.fromstring(manifest.read_bytes()).find("control")
    except (OSError, *PARSE_ERRORS):
        raise ZipCheckError("the component manifest cannot be read") from None
    if node is None:
        raise ZipCheckError("the component manifest has no control")
    return f"{prefix}_{node.get('namespace')}.{node.get('constructor')}"


def check_zip(archive_path: Path, source: Path, manifest: Path) -> list[str]:
    try:
        archive = zipfile.ZipFile(archive_path)
    except (zipfile.BadZipFile, OSError):
        return ["the file is not a readable zip"]
    problems: list[str] = []
    with archive:
        try:
            control = control_name(manifest, "tzk")
            custom = read_xml(archive, "customizations.xml")
            tables = sorted(
                t.text or "" for t in custom.findall("Entities/Entity/Name")
            )
            roles = sorted(r.get("name", "") for r in custom.findall("Roles/Role"))
            controls = [
                c.text or ""
                for c in custom.findall("CustomControls/CustomControl/Name")
            ]
            if tables != source_tables(source):
                problems.append("tables in the zip differ from the source")
            if roles != source_roles(source):
                problems.append("roles in the zip differ from the source")
            if controls != [control]:
                problems.append("the component is not listed in customizations.xml")
            solution = read_xml(archive, "solution.xml")
            roots = solution.findall("SolutionManifest/RootComponents/RootComponent")
            if [r.get("schemaName") for r in roots if r.get("type") == "66"] != [
                control
            ]:
                problems.append("the component is not a root component")
            for name in ("ControlManifest.xml", "bundle.js"):
                read_entry(archive, f"Controls/{control}/{name}")
        except ZipCheckError as error:
            problems.append(clean(str(error), 120))
    return problems


def main(argv: Sequence[str]) -> int:
    if len(argv) != 3:
        print("usage: python -m ledgerpower.zipcheck <zip> <solution/src> <manifest>")
        return 2
    problems = check_zip(Path(argv[0]), Path(argv[1]), Path(argv[2]))
    for line in problems:
        print(line)
    if problems:
        return 1
    print("zip check ok")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
