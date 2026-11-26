import re
import xml.etree.ElementTree as ET

import pytest
from hypothesis import given
from hypothesis import strategies as st
from tools.flow_svg import DiagramError, read_mermaid, render_svg

from ledgerpower.flowcheck import to_mermaid
from tests.flow_support import FLOW, definition

SMALL = 'flowchart TD\n  n0["T"]\n  n1["A"]\n  n2["B"]\n  n0 --> n1\n'
SMALL += "  n0 -->|Failed| n2\n"


def texts(svg: str) -> list[str]:
    return [str(e.text) for e in ET.fromstring(svg).iter("text")]


def test_small_chart_by_hand() -> None:
    svg = render_svg(SMALL)
    assert texts(svg) == [
        "T",
        "trigger",
        "A",
        "starts the run",
        "B",
        "after T: Failed",
    ]
    assert svg.count("<rect") == 3
    assert svg.count("<path") == 1
    assert 'viewBox="0 0 340 210"' in svg


def test_shipped_flow_shows_every_step_and_link() -> None:
    svg = render_svg(to_mermaid(FLOW))
    found = texts(svg)
    actions = definition()["actions"]
    for name, action in actions.items():
        assert name in found
        for before, statuses in action["runAfter"].items():
            assert f"after {before}: {', '.join(statuses)}" in found
    assert svg.count("<rect") == len(actions) + 1
    assert not re.search(r"https?:|href|url\(", svg)


def test_names_are_escaped() -> None:
    svg = render_svg('flowchart TD\n  n0["a<b&c"]\n')
    assert texts(svg)[0] == "a<b&c"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "not a flowchart made by to_mermaid"),
        ("graph LR\n", "not a flowchart made by to_mermaid"),
        ("flowchart TD\n  x --> y\n", "unknown line in the flowchart"),
        ("flowchart TD\n  n0 --> n1\n", "a link names an unknown node"),
    ],
)
def test_other_text_is_refused(text: str, message: str) -> None:
    with pytest.raises(DiagramError, match=f"^{re.escape(message)}$"):
        read_mermaid(text)


@given(st.text(max_size=80))
def test_any_text_is_drawn_or_refused(text: str) -> None:
    for chart in (text, f"flowchart TD\n{text}", f'flowchart TD\n  n0["{text}"]\n'):
        try:
            svg = render_svg(chart)
        except DiagramError:
            continue
        assert svg.startswith("<svg ") and svg.endswith("</svg>")
