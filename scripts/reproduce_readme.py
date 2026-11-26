import json
import re
import subprocess
import sys
import tempfile
import tomllib
from collections.abc import Callable, Sequence
from datetime import date
from pathlib import Path

from benchmarks.planted import BenchError, headline, measure, pack_succeeds
from tools.build_demo import (
    SYNTH_MONTHS,
    SYNTH_SEED,
    SYNTH_SIZE,
    format_cents,
    open_rows,
)

from ledgerpower.aging import BUCKET_KEYS
from ledgerpower.mutate import MutateError
from ledgerpower.notice import NOTICE
from ledgerpower.output import printable, run_cli
from ledgerpower.pac import PacError
from ledgerpower.synthmap import SynthError

ROOT = Path(__file__).resolve().parent.parent
GOLDEN_DAY = date(2025, 6, 30)
BUNDLE = "component/out/controls/AgingBuckets/bundle.js"
USAGE = "usage: python -m scripts.reproduce_readme --check"


class ReadmeError(Exception):
    pass


Measured = Callable[[Path], list[str]]


def read(root: Path, name: str) -> str:
    return (root / name).read_text(encoding="utf-8")


def found(root: Path, name: str, pattern: str) -> str:
    match = re.search(pattern, read(root, name))
    if match is None:
        raise ReadmeError(f"{name}: no value found")
    return match.group(1)


def file_claims(root: Path) -> list[str]:
    source = root / "solution" / "src"
    tables = len(list(source.glob("Entities/*/Entity.xml")))
    roles = len(list(source.glob("Roles/*.xml")))
    links = read(root, "solution/src/Other/Relationships.xml").count(
        "<EntityRelationship Name="
    )
    settings = json.loads(read(root, "solution/deployment-settings.json"))
    variables = len(settings["EnvironmentVariables"])
    references = len(settings["ConnectionReferences"])
    formulas = len(list(root.glob("formulas/*.fx.yaml")))
    project = tomllib.loads(read(root, "pyproject.toml"))
    python = project["project"]["requires-python"].removeprefix(">=")
    options = project["tool"]["pytest"]["ini_options"]["addopts"]
    floor = re.search(r"--cov-fail-under=(\d+)", options)
    component = found(root, "component/vitest.config.mts", r"lines: (\d+)")
    if floor is None or floor.group(1) != component:
        raise ReadmeError("the two coverage floors differ")
    dotnet = json.loads(read(root, "global.json"))["sdk"]["version"]
    node = read(root, ".nvmrc").strip().removesuffix(".0")
    seed = f"(seed {SYNTH_SEED})"
    swagger = json.loads(read(root, "connector/apiDefinition.swagger.json"))
    return [
        f"into {len(BUCKET_KEYS)} age groups",
        f"for {tables} tables, {links} relationships and {roles} security roles",
        f"with {variables} environment variables and {references} connection "
        "references",
        f"{formulas} Power Fx formulas",
        f"Python {python} or later",
        f".NET SDK {dotnet} or a later patch",
        f"Node {node} or later",
        f"at least {floor.group(1)} percent",
        seed,
        f"Swagger {swagger['swagger']}",
    ]


def golden_claim(data: Path) -> str:
    rows = open_rows(data, GOLDEN_DAY)
    total = format_cents(sum(cents for _, cents in rows))
    return (
        f"{len(rows)} invoices are open on {GOLDEN_DAY.isoformat()}, "
        f"with a total of {total} USD"
    )


def bundle_claims(root: Path) -> list[str]:
    done = subprocess.run(
        ["node", "bench/run.mjs", "--check"],
        cwd=root / "component",
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )
    if done.returncode != 0:
        raise ReadmeError("the bucket benchmark check failed; run make node-bench")
    sizes = re.findall(r"(?m)^\| (\d+) \| \d+ \| yes \|$", done.stdout)
    if len(sizes) != 3:
        raise ReadmeError("the bucket benchmark did not report its sizes")
    size = len((root / BUNDLE).read_bytes())
    return [
        f"The production bundle of the component is {size} bytes",
        f"the same totals on {sizes[0]}, {sizes[1]} and {sizes[2]} synthetic rows",
    ]


def synth_claim() -> str:
    from synthbiz.generate import Params, generate
    from synthbiz.io import write_dataset

    params = Params(
        seed=SYNTH_SEED, months=SYNTH_MONTHS, size=SYNTH_SIZE, anomaly_rate=0.02
    )
    with tempfile.TemporaryDirectory() as folder:
        write_dataset(generate(params), Path(folder))
        return golden_claim(Path(folder))


def measured_claims(root: Path) -> list[str]:
    return [headline(measure(root, pack_succeeds)), *bundle_claims(root), synth_claim()]


def prose(text: str) -> str:
    text = re.sub(r"(?s)```.*?```", " ", text)
    text = re.sub(r"`[^`\n]*`", " ", text)
    text = re.sub(r"\]\([^)\s]*\)", "]", text)
    text = re.sub(r"\[ADR [0-9]+\]", " ", text)
    text = re.sub(r'(src|width)="[^"]*"', " ", text)
    return re.sub(r"(?m)^[0-9]+\. ", "", text)


def check(text: str, claims: Sequence[str]) -> list[str]:
    problems = [f"README.md lacks: {c}" for c in claims if c not in text]
    left = text
    for known in sorted((*claims, NOTICE), key=len, reverse=True):
        left = left.replace(known, " ")
    for line in prose(left).splitlines():
        if re.search(r"\d", line):
            problems.append(
                f"README.md has a number with no check: {line.strip()[:90]}"
            )
    return problems


def main(
    argv: Sequence[str], root: Path = ROOT, measured: Measured = measured_claims
) -> int:
    if list(argv) != ["--check"]:
        print(USAGE)
        return 2
    try:
        claims = [*file_claims(root), *measured(root)]
        problems = check(read(root, "README.md"), claims)
    except (
        ReadmeError,
        BenchError,
        MutateError,
        PacError,
        SynthError,
        OSError,
        ValueError,
        LookupError,
        TypeError,
        subprocess.SubprocessError,
    ) as error:
        print(printable(f"{type(error).__name__}: {error}"))
        return 1
    for line in problems:
        print(printable(line))
    if problems:
        return 1
    print(f"README check ok: {len(claims)} claims")
    return 0


if __name__ == "__main__":
    sys.exit(run_cli(lambda: main(sys.argv[1:])))
