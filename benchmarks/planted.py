import json
import platform
import shutil
import sys
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from ledgerpower.connectorcheck import check_connector
from ledgerpower.files import WriteError, replace_file
from ledgerpower.flowcheck import check_workflows
from ledgerpower.mutate import (
    SETTINGS,
    SOURCE,
    MutateError,
    Planted,
    copy_parts,
    plant,
)
from ledgerpower.output import run_cli
from ledgerpower.pac import PacError, clean, run_command, run_pac
from ledgerpower.settings import check_settings_file
from ledgerpower.solutioncheck import (
    Finding,
    ReadError,
    XmlRefused,
    check_solution,
    parse_xml,
    read_bytes,
)

ROOT = Path(__file__).resolve().parent.parent
DOC = "docs/benchmark.md"
SEED = 42
WORKERS = 2
REFUSED = "command failed with exit code "
USAGE = "usage: python -m benchmarks.planted --check or --write"

Pack = Callable[[Path], bool]


class BenchError(Exception):
    pass


@dataclass(frozen=True)
class Row:
    planted: Planted
    baseline: str
    rules: tuple[str, ...]


def pack_succeeds(copy: Path) -> bool:
    args = ["solution", "pack", "--zipfile", str(copy / "packed.zip")]
    args += ["--folder", str(copy / SOURCE), "--packagetype", "Unmanaged"]
    try:
        run_pac(args, ROOT)
    except PacError as error:
        if str(error).startswith(REFUSED):
            return False
        raise BenchError(f"the pack did not run: {error}") from None
    return True


def well_formed(copy: Path) -> bool:
    for path in sorted(copy.rglob("*")):
        if path.suffix not in (".xml", ".json"):
            continue
        try:
            data = read_bytes(path)
        except ReadError:
            name = clean(path.relative_to(copy).as_posix(), 120)
            raise BenchError(f"cannot read {name}") from None
        try:
            if path.suffix == ".xml":
                parse_xml(data)
            else:
                json.loads(data.decode("utf-8-sig"))
        except (XmlRefused, ValueError, RecursionError):
            return False
    return True


def baseline(copy: Path, pack: Pack) -> str:
    formed = well_formed(copy)
    packed = pack(copy)
    if not formed and not packed:
        return "found: not well formed, pack failed"
    if not formed:
        return "found: not well formed"
    if not packed:
        return "found: pack failed"
    return ""


def validators(copy: Path) -> list[Finding]:
    source = copy / SOURCE
    connector = copy / "connector"
    return [
        *check_solution(source),
        *check_workflows(source),
        *check_connector(
            connector / "apiDefinition.swagger.json",
            connector / "apiProperties.json",
        ),
        *check_settings_file(copy / SETTINGS, source),
    ]


def measure_one(item: Planted, pack: Pack) -> Row:
    found = baseline(item.folder, pack)
    rules = tuple(sorted({f.rule for f in validators(item.folder)}))
    return Row(item, found, rules)


def check_clean(root: Path, pack: Pack) -> None:
    findings = validators(root)
    if findings:
        first = findings[0]
        message = f"the clean solution has findings, first {first.rule} in {first.file}"
        raise BenchError(message)


def measure(root: Path, pack: Pack, seed: int = SEED) -> list[Row]:
    planted = plant(root, seed)
    base = planted[0].folder.parent
    try:
        untouched = base / "clean"
        copy_parts(root, untouched)
        check_clean(untouched, pack)
        if baseline(untouched, pack):
            raise BenchError("the baseline fails on the clean solution")
        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            return list(pool.map(lambda item: measure_one(item, pack), planted))
    finally:
        shutil.rmtree(base, ignore_errors=True)


def counts(rows: Sequence[Row], group: str) -> tuple[int, int, int]:
    chosen = [r for r in rows if r.planted.group == group]
    return (
        len(chosen),
        sum(bool(r.baseline) for r in chosen),
        sum(bool(r.rules) for r in chosen),
    )


def headline(rows: Sequence[Row]) -> str:
    total, base, ours = counts(rows, "rule")
    unread = sum(
        r.planted.group == "rule" and not r.planted.file.startswith(f"{SOURCE}/")
        for r in rows
    )
    more, base_more, ours_more = counts(rows, "documented")
    return (
        f"Rule coverage, not import coverage: on {total} defects that we planted "
        f"to match the rules, the validators found {ours} and the baseline (well "
        f"formed files plus a successful pack) found {base}; its pack never reads "
        f"connector/ or the settings file, where {unread} of the {total} were planted. "
        f"On {more} more defects taken from documented solution import errors, the "
        f"validators found {ours_more} and the baseline found {base_more}."
    )


def results_block(rows: Sequence[Row]) -> str:
    lines = [
        "Findings of the validators on the clean copy: 0. "
        "The clean copy is well formed and packs.",
        "",
        "| Group | Planted | Found by the baseline | Found by the validators |",
        "| --- | --- | --- | --- |",
    ]
    for group, label in (
        ("rule", "Chosen by us to match a rule"),
        ("documented", "From a documented import error"),
    ):
        total, base, ours = counts(rows, group)
        lines.append(f"| {label} | {total} | {base} | {ours} |")
    lines += [
        "",
        "| Defect | Changed file | Baseline | Rules that fired |",
        "| --- | --- | --- | --- |",
    ]
    for row in rows:
        name = row.planted.name
        if row.planted.source:
            name = f"[{name}]({row.planted.source})"
        rules = ", ".join(f"`{r}`" for r in row.rules) or "not found"
        file = row.planted.file
        lines.append(f"| {name} | {file} | {row.baseline or 'not found'} | {rules} |")
    return "\n".join(lines) + "\n"


def read_text(root: Path, name: str) -> str:
    try:
        return read_bytes(root / name).decode("utf-8")
    except (ReadError, UnicodeDecodeError):
        raise BenchError(f"cannot read {name}") from None


def machine_line() -> str:
    text = read_text(ROOT, ".config/dotnet-tools.json")
    try:
        pac = json.loads(text)["tools"]["microsoft.powerapps.cli.tool"]["version"]
    except (ValueError, LookupError, TypeError, RecursionError):
        raise BenchError("cannot read the pinned CLI version") from None
    dotnet = run_command(["dotnet", "--version"], ROOT).strip()
    system = f"{platform.system()} {platform.release()} {platform.machine()}"
    if platform.system() == "Darwin":
        system = f"macOS {platform.mac_ver()[0]} {platform.machine()}"
    return (
        f"Machine of the last write: {system}, Python {platform.python_version()}, "
        f".NET SDK {dotnet}, Power Platform CLI {pac}.\n"
    )


def block(text: str, name: str) -> tuple[str, str, str]:
    start = f"<!-- {name} start -->\n"
    end = f"<!-- {name} end -->\n"
    if text.count(start) != 1 or text.count(end) != 1:
        raise BenchError(f"{DOC}: the {name} markers must appear once")
    head, rest = text.split(start)
    if end not in rest:
        raise BenchError(f"{DOC}: the {name} markers are out of order")
    inside, tail = rest.split(end)
    return head + start, inside, end + tail


def compare(root: Path, rows: Sequence[Row]) -> list[str]:
    problems = []
    if block(read_text(root, DOC), "results")[1] != results_block(rows):
        problems.append(f"{DOC}: the results differ from this run")
    if headline(rows) not in read_text(root, "README.md"):
        problems.append("README.md: the headline sentence differs from this run")
    return problems


def write(root: Path, rows: Sequence[Row], machine: str) -> None:
    text = read_text(root, DOC)
    for name, inside in (("machine", machine), ("results", results_block(rows))):
        head, _, tail = block(text, name)
        text = head + inside + tail
    replace_file(root, DOC, text.encode("utf-8"))


def main(argv: Sequence[str], root: Path = ROOT, pack: Pack = pack_succeeds) -> int:
    if list(argv) not in (["--check"], ["--write"]):
        print(USAGE)
        return 2
    try:
        rows = measure(root, pack)
        if argv[0] == "--write":
            write(root, rows, machine_line())
        problems = compare(root, rows)
    except (BenchError, MutateError, PacError, WriteError) as error:
        print(error)
        return 1
    print(headline(rows))
    for line in problems:
        print(line)
    if problems:
        return 1
    print("benchmark check ok")
    return 0


if __name__ == "__main__":
    sys.exit(run_cli(lambda: main(sys.argv[1:])))
