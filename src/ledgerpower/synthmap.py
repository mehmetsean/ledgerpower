import csv
import io
import os
import re
import stat
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from ledgerpower.money import MAX_CENTS
from ledgerpower.pac import clean

MAX_CSV_BYTES = 50_000_000
ROLE_PATTERN = re.compile(r"[A-Z][A-Z0-9_]{0,63}")
PLACEHOLDER_DOMAIN = "example.invalid"
DATE_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}")


class SynthError(Exception):
    pass


def read_text(path: Path) -> str:
    name = clean(path.name)
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        raise SynthError(f"{name}: cannot open the file") from None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise SynthError(f"{name}: not a regular file")
        chunks: list[bytes] = []
        total = 0
        while total <= MAX_CSV_BYTES:
            part = os.read(fd, MAX_CSV_BYTES + 1 - total)
            if not part:
                break
            chunks.append(part)
            total += len(part)
    except OSError:
        raise SynthError(f"{name}: cannot read the file") from None
    finally:
        os.close(fd)
    if total > MAX_CSV_BYTES:
        raise SynthError(f"{name}: file is larger than {MAX_CSV_BYTES} bytes")
    try:
        return b"".join(chunks).decode("utf-8-sig")
    except UnicodeDecodeError:
        raise SynthError(f"{name}: file is not UTF-8 text") from None


def read_rows(path: Path, columns: Sequence[str]) -> list[dict[str, str]]:
    name = clean(path.name)
    text = read_text(path)
    rows: list[dict[str, str]] = []
    try:
        reader = csv.reader(io.StringIO(text, newline=""), strict=True)
        header = next(reader, None)
        if header is None:
            raise SynthError(f"{name}: the file has no header row")
        header = [cell.strip() for cell in header]
        if len(set(header)) != len(header):
            raise SynthError(f"{name}: a column name repeats")
        for column in columns:
            if column not in header:
                raise SynthError(f"{name}: column {clean(column)} is missing")
        blank = 0
        for number, row in enumerate(reader, start=2):
            if not row:
                blank = blank or number
                continue
            if blank:
                raise SynthError(f"{name}: row {blank} is blank")
            if len(row) != len(header):
                raise SynthError(f"{name}: row {number} has {len(row)} cells")
            cells = [cell.strip() for cell in row]
            rows.append(dict(zip(header, cells, strict=True)))
    except csv.Error:
        raise SynthError(f"{name}: CSV is not well formed") from None
    return rows


def placeholder_user(role: str) -> str:
    if ROLE_PATTERN.fullmatch(role) is None:
        raise SynthError(f"role id {clean(role)} is not a synthbiz role id")
    return f"user-{role.lower().replace('_', '-')}@{PLACEHOLDER_DOMAIN}"


def parse_date(text: str, what: str) -> date:
    if DATE_PATTERN.fullmatch(text) is None:
        raise SynthError(f"{what} is not a date")
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise SynthError(f"{what} is not a date") from None


def check_id(text: str, what: str) -> str:
    if ID_PATTERN.fullmatch(text) is None:
        raise SynthError(f"{what} {clean(text)} is not a plain id")
    return text


def parse_cents(text: str, what: str) -> int:
    if not text.isascii() or not text.isdigit() or len(text) > len(str(MAX_CENTS)):
        raise SynthError(f"{what} is not a whole number of cents")
    value = int(text)
    if value > MAX_CENTS:
        raise SynthError(f"{what} is larger than {MAX_CENTS}")
    return value
