import re
import shutil
import subprocess
from pathlib import Path

import pytest
from benchmarks.planted import headline, measure
from scripts.reproduce_readme import (
    BUNDLE,
    ReadmeError,
    bundle_claims,
    check,
    file_claims,
    golden_claim,
    main,
    prose,
    synth_claim,
)

from tests.conftest import need_synthbiz
from tests.solution_support import ROOT

README = (ROOT / "README.md").read_text(encoding="utf-8")
BUNDLE_CLAIMS = [
    "The production bundle of the component is 5418 bytes",
    "the same totals on 1000, 10000 and 100000 synthetic rows",
]


def test_golden_claim_by_hand(tmp_path: Path) -> None:
    (tmp_path / "ap_invoices.csv").write_text(
        "invoice_id,invoice_date,due_date,amount_cents\n"
        "A,2025-01-01,2025-07-01,100000\n"
        "B,2025-01-01,2025-06-01,25\n",
        encoding="utf-8",
    )
    (tmp_path / "ap_payments.csv").write_text(
        "invoice_id,payment_date,amount_cents\n", encoding="utf-8"
    )
    assert golden_claim(tmp_path) == (
        "2 invoices are open on 2025-06-30, with a total of 1,000.25 USD"
    )


def test_file_claims_by_hand() -> None:
    found = file_claims(ROOT)
    assert "for 3 tables, 2 relationships and 3 security roles" in found
    assert "with 2 environment variables and 2 connection references" in found
    assert "4 Power Fx formulas" in found
    assert "into 5 age groups" in found
    assert "Node 22.22.2 or later" in found
    assert "Swagger 2.0" in found


def test_readme_holds_every_quick_claim_and_no_other_number(synth_dir: Path) -> None:
    rows = measure(ROOT, lambda copy: not broken(copy))
    claims = [*file_claims(ROOT), headline(rows), *BUNDLE_CLAIMS]
    claims.append(golden_claim(synth_dir))
    assert check(README, claims) == []


def broken(copy: Path) -> bool:
    return copy.name in ("broken-role-xml",)


def test_synth_claim_is_the_readme_sentence() -> None:
    need_synthbiz()
    assert synth_claim() in README


@pytest.mark.parametrize(
    "extra",
    ["It is 42 times faster.", "- 7 users", "Version `x` took 3 ms."],
)
def test_a_number_with_no_check_is_a_problem(extra: str) -> None:
    found = check(f"{extra}\n", [])
    assert len(found) == 1 and "no check" in found[0]


def test_a_changed_number_is_two_problems() -> None:
    found = check("It holds 5 things.\n", ["It holds 4 things"])
    assert [p.split(":")[0] for p in found] == [
        "README.md lacks",
        "README.md has a number with no check",
    ]


def test_code_links_and_list_numbers_are_not_read() -> None:
    text = "1. Run `make 2`.\n[a](docs/0009.md)\n```\n77\n```\n"
    assert not any(c.isdigit() for c in prose(text))


def test_main_passes_and_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], synth_dir: Path
) -> None:
    assert main(["--check"], ROOT, lambda root: ["ledgerpower"]) == 1
    assert "no check" in capsys.readouterr().out
    rows = measure(ROOT, lambda copy: not broken(copy))

    def everything(root: Path) -> list[str]:
        return [headline(rows), *BUNDLE_CLAIMS, golden_claim(synth_dir)]

    assert main(["--check"], ROOT, everything) == 0
    assert "README check ok" in capsys.readouterr().out
    assert main(["--check"], tmp_path, everything) == 1
    assert main([], ROOT) == 2


@pytest.mark.parametrize(
    ("error", "shown"),
    [
        (ValueError("bad\x1b"), "ValueError: bad\\x1b"),
        (KeyError("sdk"), "KeyError: 'sdk'"),
        (
            subprocess.TimeoutExpired("node", 600),
            "TimeoutExpired: Command 'node' timed out after 600 seconds",
        ),
    ],
)
def test_a_failed_measure_is_one_line(
    capsys: pytest.CaptureFixture[str], error: Exception, shown: str
) -> None:
    def fail(root: Path) -> list[str]:
        raise error

    assert main(["--check"], ROOT, fail) == 1
    assert capsys.readouterr().out == f"{shown}\n"


def test_benchmark_text_names_the_values_of_the_script() -> None:
    script = (ROOT / "component" / "bench" / "run.mjs").read_text(encoding="utf-8")
    doc = (ROOT / "docs" / "benchmark.md").read_text(encoding="utf-8")
    assert 'const AS_OF = "2025-06-30";' in script
    assert "const SIZES = [1000, 10000, 100000];" in script
    assert "const RUNS = 5;" in script
    assert "with the as-of date 2025-06-30." in doc
    assert "Each time is the median of 5 runs" in doc
    assert re.findall(r"(?m)^\| (\d+) \| \d+ \| yes \|$", doc) == [
        "1000",
        "10000",
        "100000",
    ]


def copy_root(target: Path) -> Path:
    for name in (".nvmrc", "pyproject.toml", "component/vitest.config.mts"):
        (target / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / name, target / name)
    shutil.copytree(ROOT / "solution" / "src", target / "solution" / "src")
    shutil.copy(
        ROOT / "solution" / "deployment-settings.json",
        target / "solution" / "deployment-settings.json",
    )
    shutil.copy(ROOT / "global.json", target / "global.json")
    shutil.copytree(ROOT / "connector", target / "connector")
    return target


def test_different_coverage_floors_are_an_error(tmp_path: Path) -> None:
    root = copy_root(tmp_path)
    (root / "component" / "vitest.config.mts").write_text("lines: 50", encoding="utf-8")
    differ = "^the two coverage floors differ$"
    with pytest.raises(ReadmeError, match=differ):
        file_claims(root)
    (root / "component" / "vitest.config.mts").write_text("none", encoding="utf-8")
    none = "^component/vitest\\.config\\.mts: no value found$"
    with pytest.raises(ReadmeError, match=none):
        file_claims(root)


@pytest.mark.parametrize(
    ("code", "output", "message"),
    [
        (1, "", "the bucket benchmark check failed; run make node-bench"),
        (0, "| 1000 | 5 | yes |\n", "the bucket benchmark did not report its sizes"),
        (0, "| 1 | 5 | yes |\n| 2 | 5 | yes |\n| 3 | 5 | yes |\n", ""),
    ],
)
def test_bundle_claims_read_the_benchmark(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    code: int,
    output: str,
    message: str,
) -> None:
    def fake(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess([], code, output, "")

    monkeypatch.setattr(subprocess, "run", fake)
    (tmp_path / BUNDLE).parent.mkdir(parents=True)
    (tmp_path / BUNDLE).write_bytes(b"1234567")
    if message:
        with pytest.raises(ReadmeError, match=f"^{re.escape(message)}$"):
            bundle_claims(tmp_path)
    else:
        assert bundle_claims(tmp_path) == [
            "The production bundle of the component is 7 bytes",
            "the same totals on 1, 2 and 3 synthetic rows",
        ]


@pytest.mark.parametrize(
    "command",
    [x for x in README.split("```")[1].strip().splitlines()],
)
def test_quickstart_commands_run_with_no_installed_package(command: str) -> None:
    import os
    import shlex
    import sys

    words = shlex.split(command)
    assert words[:3] == ["PYTHONPATH=src", "python3", "-m"]
    done = subprocess.run(
        [sys.executable, "-S", "-B", "-m", *words[3:]],
        cwd=ROOT,
        env={**os.environ, "PYTHONPATH": "src"},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout


def test_label_table_uses_the_three_labels() -> None:
    table = README.split("## What was checked")[1].split("\n## ")[0]
    rows = [x.split("|")[1].strip() for x in table.splitlines() if x.startswith("|")]
    assert rows[2:] == ["Ran locally", "Checked as text", "Written, not run yet"]


def test_readme_screenshots_exist_and_are_small() -> None:
    names = re.findall(r"docs/screenshots/[a-z-]+\.png", README)
    shots = sorted((ROOT / "docs" / "screenshots").iterdir())
    assert sorted(names) == [str(p.relative_to(ROOT)) for p in shots]
    assert 1 <= len(shots) <= 2
    assert all(p.stat().st_size < 300_000 for p in shots)
