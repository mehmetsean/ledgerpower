import html
import re

NODE = re.compile(r'  (n\d+)\["([^"]*)"\]')
LINK = re.compile(r"  (n\d+) -->(?:\|([^|]*)\|)? (n\d+)")
WIDTH = 340
STEP = 18
GAP = 28


class DiagramError(Exception):
    pass


def read_mermaid(text: str) -> tuple[dict[str, str], list[tuple[str, str, str]]]:
    lines = text.splitlines()
    if not lines or lines[0] != "flowchart TD":
        raise DiagramError("not a flowchart made by to_mermaid")
    nodes: dict[str, str] = {}
    links: list[tuple[str, str, str]] = []
    for line in lines[1:]:
        node = NODE.fullmatch(line)
        link = LINK.fullmatch(line)
        if node:
            nodes[node.group(1)] = node.group(2)
        elif link:
            links.append((link.group(1), link.group(3), link.group(2) or ""))
        else:
            raise DiagramError("unknown line in the flowchart")
    if not all(a in nodes and b in nodes for a, b, _ in links):
        raise DiagramError("a link names an unknown node")
    return nodes, links


def describe(nodes: dict[str, str], source: str, statuses: str) -> str:
    if not statuses:
        return "starts the run"
    return f"after {nodes[source]}: {statuses}"


def render_svg(text: str) -> str:
    nodes, links = read_mermaid(text)
    body: list[str] = []
    spoken: list[str] = []
    top = 2
    previous = ""
    for key, label in nodes.items():
        incoming = [(a, s) for a, b, s in links if b == key]
        notes = [describe(nodes, a, s) for a, s in incoming] or ["trigger"]
        height = STEP * (1 + len(notes)) + 14
        if any(a == previous for a, _ in incoming):
            x, end = WIDTH // 2, top - 2
            body.append(
                f'<path class="line" d="M{x} {top - GAP}V{end}'
                f'M{x - 5} {end - 7}L{x} {end}L{x + 5} {end - 7}"/>'
            )
        body.append(
            f'<rect class="box" x="2" y="{top}" width="{WIDTH - 4}" '
            f'height="{height}" rx="8"/>'
        )
        body.append(
            f'<text class="name" x="{WIDTH // 2}" y="{top + STEP + 2}">'
            f"{html.escape(label)}</text>"
        )
        for number, note in enumerate(notes, start=2):
            body.append(
                f'<text class="after" x="{WIDTH // 2}" '
                f'y="{top + STEP * number + 2}">{html.escape(note)}</text>'
            )
        spoken.append(f"{label} ({'; '.join(notes)})")
        top += height + GAP
        previous = key
    size = top - GAP + 2
    return (
        f'<svg class="flow" viewBox="0 0 {WIDTH} {size}" role="img" '
        'aria-labelledby="flow-title flow-desc">\n'
        '<title id="flow-title">Steps of the approval flow file</title>\n'
        f'<desc id="flow-desc">{html.escape(". ".join(spoken))}.</desc>\n'
        + "\n".join(body)
        + "\n</svg>"
    )
