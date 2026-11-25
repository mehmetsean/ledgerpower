import ast
import json
import os
import re
import tempfile
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from ledgerpower.connectorcheck import MAX_DEFINITION_BYTES, check_connector, main
from ledgerpower.solutioncheck import MAX_BYTES, Finding

ROOT = Path(__file__).resolve().parent.parent
DEFINITION = ROOT / "connector" / "apiDefinition.swagger.json"
PROPERTIES = ROOT / "connector" / "apiProperties.json"
NAME = "apiDefinition.swagger.json"
PROPS = "apiProperties.json"

Edit = Callable[[Any], None]


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def run(
    folder: Path, definition: bytes | None = None, properties: bytes | None = None
) -> list[Finding]:
    first = folder / NAME
    second = folder / PROPS
    first.write_bytes(DEFINITION.read_bytes() if definition is None else definition)
    second.write_bytes(PROPERTIES.read_bytes() if properties is None else properties)
    return check_connector(first, second)


def changed(path: Path, edit: Edit) -> bytes:
    doc = load(path)
    edit(doc)
    return json.dumps(doc).encode()


def operation(doc: Any, path: str = "/invoices") -> Any:
    return doc["paths"][path]["get"]


def query_header(doc: Any, **values: object) -> None:
    operation(doc)["parameters"].append(
        {"in": "header", "type": "string", "x-ms-summary": "H", **values}
    )


def test_shipped_files_give_zero_findings() -> None:
    assert check_connector(DEFINITION, PROPERTIES) == []


def test_shipped_definition_has_something_to_check() -> None:
    doc = load(DEFINITION)
    assert len(doc["paths"]) == 4
    assert len(doc["definitions"]) == 6


DEFINITION_CASES: list[tuple[str, Edit, list[str]]] = [
    ("version 3", lambda d: d.update(swagger="3.0"), ["swagger-version"]),
    ("version number", lambda d: d.update(swagger=2.0), ["swagger-version"]),
    ("no version", lambda d: d.pop("swagger"), ["swagger-version"]),
    ("real host", lambda d: d.update(host="api.contoso.com"), ["host-placeholder"]),
    (
        "host with a port",
        lambda d: d.update(host="a.invalid:80"),
        ["host-placeholder"],
    ),
    (
        "host that only ends in the word",
        lambda d: d.update(host="notinvalid"),
        ["host-placeholder"],
    ),
    (
        "host with a trailing newline",
        lambda d: d.update(host="a.invalid\n"),
        ["host-placeholder"],
    ),
    ("no host", lambda d: d.pop("host"), ["host-placeholder"]),
    (
        "two security definitions",
        lambda d: d["securityDefinitions"].update(
            other={"type": "basic"},
        ),
        ["security-definition"],
    ),
    (
        "no security definition",
        lambda d: d.pop("securityDefinitions"),
        ["security-definition"],
    ),
    (
        "basic security",
        lambda d: d["securityDefinitions"]["api_key"].update(type="basic"),
        ["security-definition"],
    ),
    (
        "key in the query",
        lambda d: d["securityDefinitions"]["api_key"].update({"in": "query"}),
        ["security-definition"],
    ),
    (
        "key without a header name",
        lambda d: d["securityDefinitions"]["api_key"].pop("name"),
        ["security-definition"],
    ),
    ("no requirement", lambda d: d.pop("security"), ["security-definition"]),
    (
        "operation turns security off",
        lambda d: operation(d).update(security=[]),
        ["security-definition"],
    ),
    (
        "key header not ASCII",
        lambda d: d["securityDefinitions"]["api_key"].update(name="X-Ke\u00ff"),
        ["header-ascii"],
    ),
    (
        "header parameter name not ASCII",
        lambda d: query_header(d, name="X-\u00e9"),
        ["header-ascii"],
    ),
    (
        "header parameter name with a space",
        lambda d: query_header(d, name="X Y"),
        ["header-ascii"],
    ),
    (
        "header default not ASCII",
        lambda d: query_header(d, name="X-A", default="\u00e9"),
        ["header-ascii"],
    ),
    (
        "header choice with a newline",
        lambda d: query_header(d, name="X-A", enum=["ok", "a\nb"]),
        ["header-ascii"],
    ),
    ("plain header", lambda d: query_header(d, name="X-A", default="ok"), []),
    (
        "response header name not ASCII",
        lambda d: operation(d)["responses"]["200"].update(
            headers={"X-\u00e9": {"type": "string"}}
        ),
        ["header-ascii"],
    ),
    (
        "response header default not ASCII",
        lambda d: operation(d)["responses"]["200"].update(
            headers={"X-A": {"type": "string", "default": "\u00e9"}}
        ),
        ["header-ascii"],
    ),
    (
        "response header that is a word",
        lambda d: operation(d)["responses"]["200"].update(headers={"X-A": "x"}),
        ["connector-shape"],
    ),
    ("no paths", lambda d: d.pop("paths"), ["connector-shape"]),
    ("empty paths", lambda d: d.update(paths={}), ["connector-shape"]),
    (
        "path that is a list",
        lambda d: d["paths"].update({"/x": []}),
        ["connector-shape"],
    ),
    (
        "operation that is a word",
        lambda d: d["paths"].update({"/x": {"get": "x"}}),
        ["connector-shape"],
    ),
    (
        "no operationId",
        lambda d: operation(d).pop("operationId"),
        ["operation-id"],
    ),
    (
        "blank operationId",
        lambda d: operation(d).update(operationId="  "),
        ["operation-id"],
    ),
    (
        "repeated operationId in another case",
        lambda d: operation(d).update(operationId="GETINVOICE"),
        ["operation-id"],
    ),
    ("no summary", lambda d: operation(d).pop("summary"), ["operation-text"]),
    (
        "summary with a NUL",
        lambda d: operation(d).update(summary="a\x00b"),
        ["operation-text"],
    ),
    (
        "summary of unicode spaces",
        lambda d: operation(d).update(summary="\u00a0\u2003"),
        ["operation-text"],
    ),
    ("extension in paths", lambda d: d["paths"].update({"x-note": "x"}), []),
    (
        "blank description",
        lambda d: operation(d).update(description=" "),
        ["operation-text"],
    ),
    (
        "parameter without x-ms-summary",
        lambda d: operation(d)["parameters"][0].pop("x-ms-summary"),
        ["x-ms-summary"],
    ),
    (
        "path level parameter without x-ms-summary",
        lambda d: d["paths"]["/aging"].update(
            parameters=[{"in": "query", "name": "a", "type": "string"}]
        ),
        ["x-ms-summary"],
    ),
    (
        "shared parameter without x-ms-summary",
        lambda d: d.update(parameters={"a": {"in": "query", "name": "a"}}),
        ["x-ms-summary"],
    ),
    (
        "reference parameter needs none",
        lambda d: operation(d)["parameters"].append({"$ref": "#/parameters/a"}),
        [],
    ),
    (
        "parameter that is a word",
        lambda d: operation(d)["parameters"].append("x"),
        ["connector-shape"],
    ),
    (
        "parameters that are a word",
        lambda d: operation(d).update(parameters="x"),
        ["connector-shape"],
    ),
    (
        "parameters that are one object",
        lambda d: operation(d).update(
            parameters={"in": "query", "name": "a", "x-ms-summary": "A"}
        ),
        ["connector-shape"],
    ),
    (
        "property without x-ms-summary",
        lambda d: d["definitions"]["Vendor"]["properties"]["category"].pop(
            "x-ms-summary"
        ),
        ["x-ms-summary"],
    ),
    (
        "nested property without x-ms-summary",
        lambda d: d["definitions"]["Error"]["properties"]["error"]["properties"][
            "code"
        ].pop("x-ms-summary"),
        ["x-ms-summary"],
    ),
    (
        "property in a response schema",
        lambda d: operation(d)["responses"]["200"].update(
            schema={"type": "array", "items": {"properties": {"a": {}}}}
        ),
        ["x-ms-summary"],
    ),
    (
        "property in a body parameter",
        lambda d: operation(d)["parameters"].append(
            {
                "in": "body",
                "name": "b",
                "x-ms-summary": "B",
                "schema": {"allOf": [{"properties": {"a": {}}}]},
            }
        ),
        ["x-ms-summary"],
    ),
    (
        "property under additional properties in a shared response",
        lambda d: d.update(
            responses={
                "r": {"schema": {"additionalProperties": {"properties": {"a": 1}}}}
            }
        ),
        ["x-ms-summary", "connector-shape"],
    ),
    (
        "definition that is a word",
        lambda d: d["definitions"].update(x="y"),
        ["connector-shape"],
    ),
]


@pytest.mark.parametrize(
    ("edit", "want"),
    [pytest.param(e, w, id=n) for n, e, w in DEFINITION_CASES],
)
def test_definition_rules(tmp_path: Path, edit: Edit, want: list[str]) -> None:
    result = run(tmp_path, definition=changed(DEFINITION, edit))
    assert sorted(f.rule for f in result) == sorted(want), result
    assert all(f.file == NAME for f in result)


def parameter(doc: Any) -> Any:
    return doc["properties"]["connectionParameters"]["api_key"]


PROPERTY_CASES: list[tuple[str, Edit, list[str]]] = [
    ("no properties", lambda d: d.pop("properties"), ["not an object"]),
    (
        "no connection parameters",
        lambda d: d["properties"].pop("connectionParameters"),
        ["exactly one entry"],
    ),
    (
        "two connection parameters",
        lambda d: d["properties"]["connectionParameters"].update(b={}),
        ["exactly one entry"],
    ),
    (
        "plain string type",
        lambda d: parameter(d).update(type="string"),
        ["securestring"],
    ),
    (
        "left over placeholder",
        lambda d: parameter(d)["uiDefinition"].update(
            tooltip="REPLACE_ME_API_KEY_TOOLTIP"
        ),
        ["uiDefinition tooltip"],
    ),
    (
        "blank display name",
        lambda d: parameter(d)["uiDefinition"].update(displayName=" "),
        ["uiDefinition displayName"],
    ),
    (
        "no description",
        lambda d: parameter(d)["uiDefinition"].pop("description"),
        ["uiDefinition description"],
    ),
    (
        "short color",
        lambda d: d["properties"].update(iconBrandColor="#fff"),
        ["iconBrandColor"],
    ),
    (
        "capabilities word",
        lambda d: d["properties"].update(capabilities="x"),
        ["capabilities"],
    ),
    (
        "script operations word",
        lambda d: d["properties"].update(scriptOperations="x"),
        ["scriptOperations"],
    ),
    (
        "script operations list is fine",
        lambda d: d["properties"].update(scriptOperations=[]),
        [],
    ),
    ("no publisher", lambda d: d["properties"].pop("publisher"), ["publisher"]),
    (
        "stack owner number",
        lambda d: d["properties"].update(stackOwner=1),
        ["stackOwner"],
    ),
]


@pytest.mark.parametrize(
    ("edit", "words"),
    [pytest.param(e, w, id=n) for n, e, w in PROPERTY_CASES],
)
def test_properties_rules(tmp_path: Path, edit: Edit, words: list[str]) -> None:
    result = run(tmp_path, properties=changed(PROPERTIES, edit))
    assert [(f.file, f.rule) for f in result] == [(PROPS, "properties-shape")] * len(
        words
    ), result
    for finding, word in zip(result, words, strict=True):
        assert word in finding.message


def test_message_names_the_operation(tmp_path: Path) -> None:
    data = changed(DEFINITION, lambda d: operation(d, "/aging").pop("summary"))
    assert run(tmp_path, definition=data) == [
        Finding(NAME, "operation-text", "get /aging has no summary")
    ]


@pytest.mark.parametrize("which", ["definition", "properties"])
@pytest.mark.parametrize(
    ("data", "rule"),
    [
        (b"", "connector-json"),
        (b"{", "connector-json"),
        (b"\xff", "connector-json"),
        ('{"a": 1}'.encode("utf-16"), "connector-json"),
        (b'{"a": NaN}', "connector-json"),
        (b'{"a": -Infinity}', "connector-json"),
        (b'{"a": ' + b"9" * 5000 + b"}", "connector-json"),
        (b"[" * 100_000, "connector-json"),
        (b"[]", "connector-shape"),
        (b'"text"', "connector-shape"),
        (b'{"a": 1, "a": 2}', "connector-duplicate-key"),
        (b'{"x": {"a": 1, "a": 1}}', "connector-duplicate-key"),
    ],
)
def test_bad_json_is_a_finding(
    tmp_path: Path, which: str, data: bytes, rule: str
) -> None:
    if which == "definition":
        result = run(tmp_path, definition=data)
        name = NAME
    else:
        result = run(tmp_path, properties=data)
        name = PROPS
    assert [(f.file, f.rule) for f in result] == [(name, rule)]


def test_byte_order_mark_is_accepted(tmp_path: Path) -> None:
    mark = b"\xef\xbb\xbf"
    result = run(
        tmp_path,
        definition=mark + DEFINITION.read_bytes(),
        properties=mark + PROPERTIES.read_bytes(),
    )
    assert result == []


def test_size_limit_edge(tmp_path: Path) -> None:
    body = DEFINITION.read_bytes().rstrip()
    under = body + b" " * (MAX_DEFINITION_BYTES - 1 - len(body))
    assert len(under) == 999_999
    assert run(tmp_path, definition=under) == []
    assert run(tmp_path, definition=under + b" ") == [
        Finding(NAME, "connector-size", "the file is not under 1000000 bytes")
    ]


def test_file_over_the_read_cap_is_a_finding(tmp_path: Path) -> None:
    result = run(tmp_path, definition=b" " * (MAX_BYTES + 1))
    message = f"file is larger than {MAX_BYTES} bytes"
    assert result == [Finding(NAME, "connector-file", message)]


def test_missing_link_and_pipe_are_findings(tmp_path: Path) -> None:
    gone = tmp_path / "gone.json"
    link = tmp_path / "link.json"
    link.symlink_to(DEFINITION)
    pipe = tmp_path / "pipe.json"
    os.mkfifo(pipe)
    cannot = "cannot open the file (missing, a link or no access)"
    assert check_connector(gone, link) == [
        Finding("gone.json", "connector-file", cannot),
        Finding("link.json", "connector-file", cannot),
    ]
    assert check_connector(pipe, tmp_path) == [
        Finding("pipe.json", "connector-file", "not a regular file"),
        Finding(tmp_path.name, "connector-file", "not a regular file"),
    ]


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read any file")
@settings(max_examples=40, deadline=None)
@given(st.integers(0, 0o777), st.booleans())
def test_random_modes_never_raise(mode: int, on_folder: bool) -> None:
    with tempfile.TemporaryDirectory() as folder:
        inner = Path(folder) / "c"
        inner.mkdir()
        assert run(inner) == []
        target = inner if on_folder else inner / NAME
        target.chmod(mode)
        try:
            result = check_connector(inner / NAME, inner / PROPS)
        finally:
            target.chmod(0o755)
    readable = mode & 0o100 if on_folder else mode & 0o400
    assert bool(result) != bool(readable)
    assert all(f.rule == "connector-file" for f in result)


def test_hostile_text_is_escaped_and_cut(tmp_path: Path) -> None:
    long = "\x1b[31m\u202e" + "x" * 300

    def edit(doc: Any) -> None:
        doc["definitions"][long] = {"properties": {long: {"properties": {long: {}}}}}
        doc["paths"][long] = {"get": {}}

    result = run(tmp_path, definition=changed(DEFINITION, edit))
    assert len(result) > 3
    for item in result:
        assert item.message.isascii()
        assert item.message.isprintable()
        assert len(item.message) <= 300


def test_deeply_nested_schema_does_not_recurse(tmp_path: Path) -> None:
    schema: dict[str, Any] = {"properties": {"a": {}}}
    for _ in range(300):
        schema = {"items": schema}
    data = changed(DEFINITION, lambda d: d["definitions"].update(deep=schema))
    assert [f.rule for f in run(tmp_path, definition=data)] == ["x-ms-summary"]


json_values = st.recursive(
    st.none() | st.booleans() | st.integers() | st.text(max_size=8),
    lambda children: (
        st.lists(children, max_size=4)
        | st.dictionaries(
            st.sampled_from(
                [
                    "swagger",
                    "host",
                    "paths",
                    "get",
                    "post",
                    "parameters",
                    "responses",
                    "schema",
                    "properties",
                    "items",
                    "allOf",
                    "definitions",
                    "securityDefinitions",
                    "security",
                    "headers",
                    "in",
                    "name",
                    "type",
                    "enum",
                    "default",
                    "connectionParameters",
                    "uiDefinition",
                    "$ref",
                    "x",
                ]
            ),
            children,
            max_size=5,
        )
    ),
    max_leaves=25,
)


@settings(max_examples=300, deadline=None)
@given(json_values, json_values)
def test_random_json_never_raises(first: object, second: object) -> None:
    with tempfile.TemporaryDirectory() as folder:
        result = run(
            Path(folder), json.dumps(first).encode(), json.dumps(second).encode()
        )
    assert result
    assert all(isinstance(item, Finding) for item in result)


@settings(max_examples=150, deadline=None)
@given(st.data())
def test_random_edits_of_the_shipped_files_never_raise(data: st.DataObject) -> None:
    doc = load(DEFINITION)
    node = doc
    for _ in range(data.draw(st.integers(0, 6))):
        keys = list(node) if isinstance(node, dict) else list(range(len(node)))
        if not keys:
            break
        key = data.draw(st.sampled_from(keys))
        if not isinstance(node[key], dict | list) or data.draw(st.booleans()):
            node[key] = data.draw(json_values)
            break
        node = node[key]
    with tempfile.TemporaryDirectory() as folder:
        result = run(Path(folder), json.dumps(doc).encode())
    assert all(isinstance(item, Finding) for item in result)


@settings(max_examples=60, deadline=None)
@given(st.data())
def test_cut_off_files_give_a_finding(data: st.DataObject) -> None:
    for path, name in ((DEFINITION, NAME), (PROPERTIES, PROPS)):
        whole = path.read_bytes().rstrip()
        cut = whole[: data.draw(st.integers(0, len(whole) - 1))]
        with tempfile.TemporaryDirectory() as folder:
            if path == DEFINITION:
                result = run(Path(folder), definition=cut)
            else:
                result = run(Path(folder), properties=cut)
        assert [(f.file, f.rule) for f in result] == [(name, "connector-json")]


text_value = st.sampled_from([None, "", "  ", "a", "b", "A"])
entry = st.fixed_dictionaries(
    {
        "operationId": text_value,
        "summary": text_value,
        "description": text_value,
        "parameters": st.lists(text_value, max_size=3),
        "properties": st.lists(text_value, max_size=3),
    }
)


def naive_counts(rows: list[dict[str, Any]]) -> Counter[str]:
    result: Counter[str] = Counter()
    names = [r["operationId"] for r in rows]
    for number, row in enumerate(rows):
        name = row["operationId"]
        earlier = [n.lower() for n in names[:number] if n and n.strip()]
        if not name or not name.strip() or name.lower() in earlier:
            result["operation-id"] += 1
        for key in ("summary", "description"):
            if row[key] not in ("a", "b", "A"):
                result["operation-text"] += 1
        for value in row["parameters"] + row["properties"]:
            if value not in ("a", "b", "A"):
                result["x-ms-summary"] += 1
    return result


@settings(max_examples=150, deadline=None)
@given(st.lists(entry, min_size=1, max_size=4))
def test_operation_rules_agree_with_a_plain_count(
    rows: list[dict[str, Any]],
) -> None:
    doc = load(DEFINITION)
    doc["paths"] = {}
    for number, row in enumerate(rows):
        props = {
            f"p{i}": {} if value is None else {"x-ms-summary": value}
            for i, value in enumerate(row["properties"])
        }
        doc["definitions"][f"D{number}"] = {"properties": props}
        item = {
            key: row[key]
            for key in ("operationId", "summary", "description")
            if row[key] is not None
        }
        item["parameters"] = [
            {"in": "query", "name": f"q{i}"}
            | ({} if value is None else {"x-ms-summary": value})
            for i, value in enumerate(row["parameters"])
        ]
        doc["paths"][f"/r{number}"] = {"get": item}
    with tempfile.TemporaryDirectory() as folder:
        result = run(Path(folder), json.dumps(doc).encode())
    assert Counter(f.rule for f in result) == naive_counts(rows)


def test_every_rule_has_a_negative_fixture() -> None:
    source = ROOT / "src" / "ledgerpower" / "connectorcheck.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    used = {
        node.args[0].value
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "add"
        and node.args
        and isinstance(node.args[0], ast.Constant)
        and isinstance(node.args[0].value, str)
        and re.fullmatch(r"[a-z-]+", node.args[0].value)
    }
    covered = {rule for _, _, want in DEFINITION_CASES for rule in want}
    covered |= {"properties-shape", "connector-file", "connector-json"}
    covered |= {"connector-size", "connector-duplicate-key"}
    assert len(used) == 13
    assert used == covered


def test_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main([str(DEFINITION), str(PROPERTIES)]) == 0
    assert capsys.readouterr().out == "connector check ok\n"
    bad = tmp_path / NAME
    bad.write_bytes(changed(DEFINITION, lambda d: d.update(swagger="3.0")))
    assert main([str(bad), str(PROPERTIES)]) == 1
    assert capsys.readouterr().out == (
        f"{NAME}: swagger-version: swagger is not the text 2.0\n"
    )
    assert main([]) == 2
    assert "usage" in capsys.readouterr().out
