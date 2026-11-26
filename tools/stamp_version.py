import re
import sys
from collections.abc import Sequence
from pathlib import Path

from ledgerpower.files import WriteError, replace_file
from ledgerpower.solutioncheck import ReadError, read_bytes

ROOT = Path(__file__).resolve().parent.parent
NUMBER = r"(0|[1-9][0-9]{0,3})"
VERSION = re.compile(rf"{NUMBER}\.{NUMBER}\.{NUMBER}")
PLACES = (
    ("solution/src/Other/Solution.xml", r"(<Version>)[^<]*(</Version>)", ".0"),
    (
        "component/AgingBuckets/ControlManifest.Input.xml",
        r'(<control [^>]*? version=")[^"]*(")',
        "",
    ),
    ("component/package.json", r'(?m)^(  "version": ")[^"]*(")', ""),
    ("component/package-lock.json", r'(?m)^(  "version": ")[^"]*(")', ""),
    (
        "component/package-lock.json",
        r'("": \{\s+"name": "ledgerpower-aging-buckets",\s+"version": ")[^"]*(")',
        "",
    ),
    ("src/ledgerpower/__init__.py", r'(?m)^(__version__ = ")[^"]*(")', ""),
)


class StampError(Exception):
    pass


def read(root: Path, name: str) -> bytes:
    try:
        return read_bytes(root / name)
    except ReadError:
        raise StampError(f"cannot read {name}") from None


def read_version(root: Path) -> str:
    text = read(root, "VERSION").decode("utf-8", "replace").removesuffix("\n")
    if VERSION.fullmatch(text) is None:
        raise StampError("VERSION must hold one version as number.number.number")
    return text


def plan(root: Path) -> dict[str, tuple[bytes, bytes]]:
    version = read_version(root)
    old: dict[str, bytes] = {}
    new: dict[str, str] = {}
    for name, pattern, suffix in PLACES:
        if name not in old:
            old[name] = read(root, name)
            try:
                new[name] = old[name].decode("utf-8")
            except UnicodeDecodeError:
                raise StampError(f"{name} is not UTF-8") from None
        found = len(re.findall(pattern, new[name]))
        if found != 1:
            message = f"{name}: expected one version place, found {found}"
            raise StampError(message)
        new[name] = re.sub(pattern, rf"\g<1>{version}{suffix}\g<2>", new[name])
    return {name: (old[name], new[name].encode("utf-8")) for name in old}


def stale(root: Path) -> list[str]:
    return sorted(name for name, (old, new) in plan(root).items() if old != new)


def write(root: Path) -> list[str]:
    changes = {n: pair for n, pair in plan(root).items() if pair[0] != pair[1]}
    done: list[str] = []
    try:
        for name, (_, new) in changes.items():
            replace_file(root / name, new)
            done.append(name)
    except BaseException:
        for name in done:
            replace_file(root / name, changes[name][0])
        raise
    return done


def main(argv: Sequence[str], root: Path = ROOT) -> int:
    if list(argv) not in (["--check"], ["--write"]):
        print("usage: python tools/stamp_version.py --check or --write")
        return 2
    try:
        version = read_version(root)
        if argv[0] == "--write":
            for name in write(root):
                print(f"stamped {name}")
        found = stale(root)
    except (StampError, WriteError) as error:
        print(error)
        return 1
    for name in found:
        print(f"{name}: version differs from VERSION {version}")
    if found:
        return 1
    print(f"version check ok: {version}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
