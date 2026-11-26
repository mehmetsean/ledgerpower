import json
import re
from pathlib import Path

import pytest

from ledgerpower.flowcheck import main, to_mermaid
from ledgerpower.flowsim import FlowError
from tests.flow_support import FLOW, load_flow
from tests.solution_support import SOURCE
from tests.test_flowcheck import TRIGGER, inner


def test_mermaid_text_of_a_small_flow(tmp_path: Path) -> None:
    doc = load_flow()
    step = {"type": "Compose", "inputs": 1}
    inner(doc)["actions"] = {
        'a"]; click x': {**step, "runAfter": {}},
        "b": {**step, "runAfter": {'a"]; click x': ["Failed", "TimedOut"]}},
    }
    path = tmp_path / "flow.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    assert to_mermaid(path) == (
        "flowchart TD\n"
        f'  n0["{TRIGGER}"]\n'
        '  n1["a___ click x"]\n'
        '  n2["b"]\n'
        "  n0 --> n1\n"
        "  n1 -->|Failed, TimedOut| n2\n"
    )


def test_mermaid_of_the_shipped_flow_has_every_step_and_link() -> None:
    lines = to_mermaid(FLOW).splitlines()
    assert lines[0] == "flowchart TD"
    assert sum("[" in line for line in lines) == 8
    assert lines[-1] == "  n6 -->|Succeeded, Failed, TimedOut| n7"
    assert "  n2 -->|Succeeded, TimedOut| n3" in lines
    assert len(lines) == 1 + 8 + 7


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"[]", "the top level is not an object"),
        (b"{", "the file is not well formed UTF-8 JSON"),
        (b"{}", "the definition is not an object"),
    ],
)
def test_mermaid_refuses_a_bad_file(tmp_path: Path, data: bytes, message: str) -> None:
    path = tmp_path / "flow.json"
    path.write_bytes(data)
    with pytest.raises(FlowError, match=f"^{re.escape(message)}$"):
        to_mermaid(path)


def test_mermaid_refuses_a_missing_file(tmp_path: Path) -> None:
    message = "cannot open the file (missing, a link or no access)"
    with pytest.raises(FlowError, match=f"^{re.escape(message)}$"):
        to_mermaid(tmp_path / "none.json")


def test_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main([str(SOURCE)]) == 0
    assert capsys.readouterr().out == "flow check ok\n"
    assert main([str(tmp_path)]) == 1
    assert capsys.readouterr().out == (
        "Workflows: flow-file: no flow file in the Workflows folder\n"
    )
    assert main([]) == 2
    assert capsys.readouterr().out == (
        "usage: python -m ledgerpower.flowcheck <solution/src>\n"
    )
