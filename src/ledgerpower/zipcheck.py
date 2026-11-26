import lzma
import sys
import xml.etree.ElementTree as ET
import zipfile
import zlib
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

from ledgerpower.notice import NOTICE, VERSION
from ledgerpower.output import run_cli
from ledgerpower.pac import clean
from ledgerpower.solutioncheck import ReadError, XmlRefused, parse_xml, read_bytes

MAX_ENTRY_BYTES = 5_000_000
ENTRY_MESSAGES = {
    "encoding": "is not UTF-8 text",
    "doctype": "has a document type",
    "parse": "is not well formed XML",
}
SOURCE_MESSAGES = {"encoding": "is not UTF-8 text", "doctype": "has a document type"}
ZIP_ERRORS = (
    zipfile.BadZipFile,
    zlib.error,
    lzma.LZMAError,
    OSError,
    RuntimeError,
    EOFError,
    ValueError,
)
EXACT_FOLDERS = (
    "appmodules/",
    "appmodulesitemaps/",
    "environmentvariabledefinitions/",
    "workflows/",
)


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
    except ZIP_ERRORS:
        raise ZipCheckError(f"entry {name} cannot be read") from None
    return data


def read_xml(archive: zipfile.ZipFile, name: str) -> ET.Element:
    data = read_entry(archive, name)
    try:
        return parse_xml(data)
    except XmlRefused as error:
        raise ZipCheckError(f"entry {name} {ENTRY_MESSAGES[error.kind]}") from None


def source_tables(source: Path) -> list[str]:
    return sorted(p.parent.name for p in (source / "Entities").glob("*/Entity.xml"))


def parse_source(path: Path, what: str) -> ET.Element:
    try:
        return parse_xml(read_bytes(path))
    except XmlRefused as error:
        if error.kind == "parse":
            raise ZipCheckError(f"{what} cannot be read") from None
        raise ZipCheckError(f"{what} {SOURCE_MESSAGES[error.kind]}") from None
    except ReadError:
        raise ZipCheckError(f"{what} cannot be read") from None


def source_roles(source: Path) -> list[str]:
    names = []
    for path in (source / "Roles").glob("*.xml"):
        names.append(parse_source(path, "a role file in the source").get("name", ""))
    return sorted(names)


def source_apps(source: Path) -> list[tuple[str, str]]:
    found = []
    for path in (source / "AppModules").glob("*/AppModule.xml"):
        root = parse_source(path, "an app module file in the source")
        found.append((path.parent.name, root.findtext("AppModuleId") or ""))
    return sorted(found)


def source_site_maps(source: Path) -> list[str]:
    folder = source / "AppModuleSiteMaps"
    return sorted(p.parent.name for p in folder.glob("*/AppModuleSiteMap.xml"))


def source_flows(source: Path) -> list[tuple[str, str]]:
    found = []
    for path in (source / "Workflows").glob("*.json.data.xml"):
        root = parse_source(path, "a flow data file in the source")
        name = "/Workflows/" + path.name.removesuffix(".data.xml")
        found.append((name, root.get("WorkflowId", "")))
    return sorted(found)


def source_variables(source: Path) -> list[str]:
    folder = source / "environmentvariabledefinitions"
    return sorted(
        p.parent.name for p in folder.glob("*/environmentvariabledefinition.xml")
    )


def reference_names(root: ET.Element) -> list[str]:
    items = root.findall("connectionreferences/connectionreference")
    return sorted(i.get("connectionreferencelogicalname", "") for i in items)


def source_references(source: Path) -> list[str]:
    path = source / "Other" / "Customizations.xml"
    return reference_names(parse_source(path, "the customizations file in the source"))


def check_flow_parts(
    archive: zipfile.ZipFile,
    source: Path,
    custom: ET.Element,
    roots: list[ET.Element],
) -> list[str]:
    problems: list[str] = []
    flows = source_flows(source)
    listed = [
        w.findtext("JsonFileName", "") for w in custom.findall("Workflows/Workflow")
    ]
    if sorted(listed) != [name for name, _ in flows]:
        problems.append("the flows in the zip differ from the source")
    for name, _ in flows:
        entry = name.removeprefix("/")
        try:
            wanted = read_bytes(source / entry)
        except ReadError:
            raise ZipCheckError("a flow file in the source cannot be read") from None
        if entry not in archive.namelist():
            problems.append(f"entry {clean(entry, 120)} is missing")
        elif read_entry(archive, entry) != wanted:
            problems.append(f"entry {clean(entry, 120)} differs from the source")
    found = sorted(r.get("id", "") for r in roots if r.get("type") == "29")
    if found != sorted(flow_id for _, flow_id in flows):
        problems.append("the flows are not the root components of the zip")
    variables = source_variables(source)
    for variable in variables:
        entry = (
            f"environmentvariabledefinitions/{variable}/"
            "environmentvariabledefinition.xml"
        )
        problems += root_name(archive, entry, "environmentvariabledefinition")
    found = sorted(r.get("schemaName", "") for r in roots if r.get("type") == "380")
    if found != variables:
        problems.append("the variables are not the root components of the zip")
    if reference_names(custom) != source_references(source):
        problems.append("the connection references in the zip differ from the source")
    return problems


def extra_entries(archive: zipfile.ZipFile, source: Path) -> list[str]:
    wanted = {name.removeprefix("/") for name, _ in source_flows(source)}
    wanted |= {f"AppModules/{n}/AppModule.xml" for n, _ in source_apps(source)}
    wanted |= {
        f"AppModuleSiteMaps/{n}/AppModuleSiteMap.xml" for n in source_site_maps(source)
    }
    wanted |= {
        f"environmentvariabledefinitions/{n}/environmentvariabledefinition.xml"
        for n in source_variables(source)
    }
    problems = []
    for name in sorted(archive.namelist()):
        parts = name.removesuffix("/").split("/")
        odd = "\\" in name or any(p in ("", ".", "..") for p in parts)
        inside = name.casefold().startswith(EXACT_FOLDERS)
        if odd or (inside and name not in wanted):
            problems.append(f"entry {clean(name, 120)} is not in the source")
    return problems


def source_version(path: Path) -> str:
    try:
        text = read_bytes(path).decode("utf-8").removesuffix("\n")
    except (ReadError, UnicodeDecodeError):
        raise ZipCheckError("the VERSION file cannot be read") from None
    if VERSION.fullmatch(text) is None:
        raise ZipCheckError("the VERSION file holds no version")
    return text


def control_version(root: ET.Element) -> str:
    node = root.find("control")
    return "" if node is None else node.get("version", "")


def check_stamps(
    archive: zipfile.ZipFile,
    version_file: Path,
    solution: ET.Element,
    control: str,
) -> list[str]:
    problems = []
    wanted = source_version(version_file)
    if solution.findtext("SolutionManifest/Version") != f"{wanted}.0":
        problems.append("the solution version in the zip differs from VERSION")
    notes = solution.findall("SolutionManifest/Descriptions/Description")
    if [n.get("description") for n in notes] != [NOTICE]:
        problems.append("the solution description in the zip is not the license notice")
    built = read_xml(archive, f"Controls/{control}/ControlManifest.xml")
    if control_version(built) != wanted:
        problems.append("the component version in the zip differs from VERSION")
    return problems


def control_name(manifest: Path, prefix: str) -> str:
    node = parse_source(manifest, "the component manifest").find("control")
    if node is None:
        raise ZipCheckError("the component manifest has no control")
    return f"{prefix}_{node.get('namespace')}.{node.get('constructor')}"


def root_name(archive: zipfile.ZipFile, entry: str, tag: str) -> list[str]:
    shown = clean(entry, 120)
    if entry not in archive.namelist():
        return [f"entry {shown} is missing"]
    if read_xml(archive, entry).tag != tag:
        return [f"entry {shown} has no {tag} root"]
    return []


def check_zip(
    archive_path: Path, source: Path, manifest: Path, version_file: Path
) -> list[str]:
    try:
        archive = zipfile.ZipFile(archive_path)
    except ZIP_ERRORS:
        return ["the file is not a readable zip"]
    problems: list[str] = []
    with archive:
        counts = Counter(archive.namelist())
        repeated = sorted(n for n, c in counts.items() if c > 1)
        if repeated:
            return [clean(f"entry {repeated[0]} repeats in the zip", 120)]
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
            apps = source_apps(source)
            site_maps = source_site_maps(source)
            for folder, _ in apps:
                entry = f"AppModules/{folder}/AppModule.xml"
                problems += root_name(archive, entry, "AppModule")
            for folder in site_maps:
                entry = f"AppModuleSiteMaps/{folder}/AppModuleSiteMap.xml"
                problems += root_name(archive, entry, "AppModuleSiteMap")
            found_maps = sorted(
                r.get("schemaName", "") for r in roots if r.get("type") == "62"
            )
            if found_maps != site_maps:
                problems.append("the site maps are not the root components of the zip")
            wanted = sorted(app_id for _, app_id in apps)
            found = sorted(r.get("id", "") for r in roots if r.get("type") == "80")
            if found != wanted:
                problems.append(
                    "the app modules are not the root components of the zip"
                )
            for name in ("ControlManifest.xml", "bundle.js"):
                read_entry(archive, f"Controls/{control}/{name}")
            problems += check_flow_parts(archive, source, custom, roots)
            problems += extra_entries(archive, source)
            problems += check_stamps(archive, version_file, solution, control)
        except ZipCheckError as error:
            problems.append(clean(str(error), 120))
    return problems


def main(argv: Sequence[str]) -> int:
    if len(argv) != 4:
        print(
            "usage: python -m ledgerpower.zipcheck "
            "<zip> <solution/src> <manifest> <VERSION>"
        )
        return 2
    archive, source, manifest, version_file = (Path(a) for a in argv)
    problems = check_zip(archive, source, manifest, version_file)
    for line in problems:
        print(line)
    if problems:
        return 1
    print("zip check ok")
    return 0


if __name__ == "__main__":
    sys.exit(run_cli(lambda: main(sys.argv[1:])))
