import xml.etree.ElementTree as ET
from pathlib import Path

from ledgerpower.pac import clean, run_pac
from ledgerpower.solutioncheck import XML_MESSAGES, XmlRefused, finder_file, parse_xml

XSI = "http://www.w3.org/2001/XMLSchema-instance"
MAX_FILE_BYTES = 20_000_000
BOM = b"\xef\xbb\xbf"

ET.register_namespace("xsi", XSI)


class RoundTripError(Exception):
    pass


def _parse(data: bytes) -> ET.Element:
    try:
        return parse_xml(data)
    except XmlRefused as error:
        raise RoundTripError(XML_MESSAGES[error.kind]) from None


def normalize_xml(data: bytes) -> str:
    root = _parse(data)
    for manifest in root.iter("SolutionManifest"):
        for managed in manifest.findall("Managed"):
            managed.text = None
    text = ET.tostring(root, encoding="unicode")
    return ET.canonicalize(text, strip_text=True)


def is_empty_xml(data: bytes) -> bool:
    root = _parse(data)
    return len(root) == 0 and not root.attrib and not (root.text or "").strip()


def _read(path: Path, name: str) -> bytes:
    if path.is_symlink():
        raise RoundTripError(f"link not allowed: {clean(name)}")
    if path.stat().st_size > MAX_FILE_BYTES:
        raise RoundTripError(f"file too large: {clean(name)}")
    return path.read_bytes()


def snapshot(folder: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    for path in sorted(folder.rglob("*")):
        name = path.relative_to(folder).as_posix()
        if path.is_dir() and not path.is_symlink():
            continue
        if finder_file(path):
            continue
        data = _read(path, name)
        if path.suffix.lower() == ".xml":
            if is_empty_xml(data):
                continue
            result[name] = normalize_xml(data)
        else:
            text = data.removeprefix(BOM).replace(b"\r\n", b"\n")
            result[name] = text.decode("latin-1")
    return result


def compare(source: Path, unpacked: Path) -> list[str]:
    before = snapshot(source)
    after = snapshot(unpacked)
    problems = [
        f"content differs: {name}"
        for name in sorted(before.keys() & after.keys())
        if before[name] != after[name]
    ]
    problems += [
        f"missing after round trip: {name}"
        for name in sorted(before.keys() - after.keys())
    ]
    problems += [
        f"extra after round trip: {name}"
        for name in sorted(after.keys() - before.keys())
    ]
    return problems


def round_trip(repo_root: Path, source: Path, work: Path) -> list[str]:
    zipfile = work / "solution.zip"
    unpacked = work / "unpacked"
    run_pac(
        [
            "solution",
            "pack",
            "--zipfile",
            str(zipfile),
            "--folder",
            str(source),
            "--packagetype",
            "Unmanaged",
        ],
        repo_root,
    )
    run_pac(
        [
            "solution",
            "unpack",
            "--zipfile",
            str(zipfile),
            "--folder",
            str(unpacked),
            "--packagetype",
            "Unmanaged",
        ],
        repo_root,
    )
    return compare(source, unpacked)
