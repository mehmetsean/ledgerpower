import re
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ledgerpower.roundtrip import (
    RoundTripError,
    compare,
    is_empty_xml,
    normalize_xml,
    snapshot,
)

XML = b'<?xml version="1.0"?><R><A x="1" y="2"/><B>t</B></R>'


def test_attribute_order_does_not_matter() -> None:
    other = b'<?xml version="1.0"?><R><A y="2" x="1"/><B>t</B></R>'
    assert normalize_xml(XML) == normalize_xml(other)


def test_bom_and_crlf_do_not_matter() -> None:
    plain = b"<R>\n  <A/>\n</R>"
    fancy = b"\xef\xbb\xbf<R>\r\n  <A/>\r\n</R>"
    assert normalize_xml(plain) == normalize_xml(fancy)


def test_whitespace_between_elements_does_not_matter() -> None:
    assert normalize_xml(b"<R><A/><B/></R>") == normalize_xml(
        b"<R>\n    <A/>\n\n    <B/>\n</R>"
    )


def test_empty_element_forms_are_equal() -> None:
    assert normalize_xml(b"<R><A></A></R>") == normalize_xml(b"<R><A/></R>")


def test_comments_do_not_matter() -> None:
    assert normalize_xml(b"<R><!-- x --><A/></R>") == normalize_xml(b"<R><A/></R>")


def test_text_change_is_seen() -> None:
    assert normalize_xml(b"<R><A>1</A></R>") != normalize_xml(b"<R><A>2</A></R>")


def test_attribute_change_is_seen() -> None:
    assert normalize_xml(b'<R><A x="1"/></R>') != normalize_xml(b'<R><A x="2"/></R>')


def test_element_order_is_seen() -> None:
    assert normalize_xml(b"<R><A/><B/></R>") != normalize_xml(b"<R><B/><A/></R>")


def test_managed_value_under_manifest_is_ignored() -> None:
    two = b"<I><SolutionManifest><Managed>2</Managed></SolutionManifest></I>"
    zero = b"<I><SolutionManifest><Managed>0</Managed></SolutionManifest></I>"
    assert normalize_xml(two) == normalize_xml(zero)


def test_managed_value_elsewhere_is_not_ignored() -> None:
    two = b"<I><Other><Managed>2</Managed></Other></I>"
    zero = b"<I><Other><Managed>0</Managed></Other></I>"
    assert normalize_xml(two) != normalize_xml(zero)


def test_unique_name_under_manifest_is_not_ignored() -> None:
    a = b"<I><SolutionManifest><UniqueName>a</UniqueName></SolutionManifest></I>"
    b = b"<I><SolutionManifest><UniqueName>b</UniqueName></SolutionManifest></I>"
    assert normalize_xml(a) != normalize_xml(b)


def test_namespaced_attribute_is_kept() -> None:
    ns = 'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"'
    nil = f'<R {ns}><A xsi:nil="true"></A></R>'.encode()
    plain = f"<R {ns}><A></A></R>".encode()
    assert normalize_xml(nil) != normalize_xml(plain)


@pytest.mark.parametrize("data", [b"", b"<R>", b"not xml", b"<R></S>"])
def test_bad_xml_is_a_clean_error(data: bytes) -> None:
    with pytest.raises(RoundTripError, match=re.escape("XML is not well formed")):
        normalize_xml(data)


@pytest.mark.parametrize(
    "data",
    [b"\xff\xfe", "<R/>".encode("utf-16"), "<R/>".encode("utf-32"), b"<R/>\x00"],
)
def test_only_utf_8_is_read(data: bytes) -> None:
    message = "XML is not UTF-8 text"
    for read in (normalize_xml, is_empty_xml):
        with pytest.raises(RoundTripError, match=f"^{re.escape(message)}$"):
            read(data)


@pytest.mark.parametrize(
    "data",
    [
        b"<!DOCTYPE R><R/>",
        b'<!DOCTYPE R [<!ENTITY a "b">]><R>&a;</R>',
    ],
)
def test_document_types_are_refused(data: bytes) -> None:
    message = "a document type or entity is not allowed"
    for read in (normalize_xml, is_empty_xml):
        with pytest.raises(RoundTripError, match=f"^{re.escape(message)}$"):
            read(data)


def test_character_references_equal_their_text() -> None:
    assert normalize_xml(b"<R>&#65;&amp;</R>") == normalize_xml(b"<R>A&#38;</R>")


@given(st.binary(max_size=200))
def test_random_bytes_never_raise_anything_else(data: bytes) -> None:
    try:
        normalize_xml(data)
    except RoundTripError:
        pass


ATTRS = st.dictionaries(
    st.from_regex(r"[a-z]{1,5}", fullmatch=True),
    st.from_regex(r"[a-z0-9]{0,5}", fullmatch=True),
    min_size=1,
    max_size=5,
)


def build_element(pairs: list[tuple[str, str]]) -> bytes:
    body = " ".join(f'{k}="{v}"' for k, v in pairs)
    return f"<R {body}/>".encode()


@given(ATTRS.flatmap(lambda d: st.tuples(st.just(d), st.permutations(list(d.items())))))
def test_attribute_permutation_property(
    case: tuple[dict[str, str], list[tuple[str, str]]],
) -> None:
    attrs, shuffled = case
    assert normalize_xml(build_element(list(attrs.items()))) == normalize_xml(
        build_element(shuffled)
    )


def test_is_empty_xml() -> None:
    assert is_empty_xml(b"<R/>")
    assert is_empty_xml(b"<R>\n  </R>")
    assert not is_empty_xml(b"<R><A/></R>")
    assert not is_empty_xml(b"<R>text</R>")
    assert not is_empty_xml(b'<R x="1"/>')


def write(folder: Path, name: str, data: bytes) -> None:
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def test_snapshot_drops_empty_xml_and_keys_by_relative_path(tmp_path: Path) -> None:
    write(tmp_path, "Other/A.xml", b"<R><A/></R>")
    write(tmp_path, "Other/Empty.xml", b"<R/>")
    write(tmp_path, "Notes/b.txt", b"x\r\ny")
    snap = snapshot(tmp_path)
    assert sorted(snap) == ["Notes/b.txt", "Other/A.xml"]
    assert snap["Notes/b.txt"] == "x\ny"


def test_snapshot_refuses_links(tmp_path: Path) -> None:
    write(tmp_path, "a.txt", b"x")
    (tmp_path / "ln").symlink_to(tmp_path / "a.txt")
    with pytest.raises(RoundTripError, match=re.escape("link not allowed: ln")):
        snapshot(tmp_path)


def test_snapshot_error_text_is_escaped_and_cut(tmp_path: Path) -> None:
    name = "bad\x1b[31m" + "z" * 200
    write(tmp_path, name, b"x")
    (tmp_path / "ln").symlink_to(tmp_path / name)
    with pytest.raises(RoundTripError, match=f"^{re.escape('link not allowed: ln')}$"):
        snapshot(tmp_path)


def test_compare_equal_folders(tmp_path: Path) -> None:
    a, b = tmp_path / "a", tmp_path / "b"
    write(a, "Other/S.xml", b'<R x="1" y="2"/>')
    write(b, "Other/S.xml", b'\xef\xbb\xbf<R y="2"\r\n x="1"/>')
    assert compare(a, b) == []


def test_compare_reports_each_kind_of_difference(tmp_path: Path) -> None:
    a, b = tmp_path / "a", tmp_path / "b"
    write(a, "same.xml", b"<R><A/></R>")
    write(b, "same.xml", b"<R><A/></R>")
    write(a, "gone.txt", b"1")
    write(b, "extra.txt", b"1")
    write(a, "changed.txt", b"1")
    write(b, "changed.txt", b"2")
    assert compare(a, b) == [
        "content differs: changed.txt",
        "missing after round trip: gone.txt",
        "extra after round trip: extra.txt",
    ]


def test_compare_ignores_an_empty_file_that_unpack_drops(tmp_path: Path) -> None:
    a, b = tmp_path / "a", tmp_path / "b"
    write(a, "Other/Relationships.xml", b"<EntityRelationships/>")
    write(a, "Other/S.xml", b"<R><A/></R>")
    write(b, "Other/S.xml", b"<R><A/></R>")
    assert compare(a, b) == []


def test_compare_flags_a_non_empty_file_that_unpack_drops(tmp_path: Path) -> None:
    a, b = tmp_path / "a", tmp_path / "b"
    write(
        a, "Other/Relationships.xml", b"<EntityRelationships><X/></EntityRelationships>"
    )
    b.mkdir()
    assert compare(a, b) == ["missing after round trip: Other/Relationships.xml"]


def test_snapshot_refuses_a_file_over_the_size_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("ledgerpower.roundtrip.MAX_FILE_BYTES", 10)
    write(tmp_path, "big.txt", b"x" * 11)
    write(tmp_path, "ok.txt", b"x" * 10)
    with pytest.raises(RoundTripError, match=re.escape("file too large: big.txt")):
        snapshot(tmp_path)
    (tmp_path / "big.txt").unlink()
    assert sorted(snapshot(tmp_path)) == ["ok.txt"]


def test_a_finder_file_is_left_out_on_both_sides(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    (tmp_path / "a" / ".DS_Store").write_bytes(b"x")
    assert compare(tmp_path / "a", tmp_path / "b") == []
