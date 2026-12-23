"""Small shared helpers: canonical JSON, digests, atomic writes, time and CSV/Parquet output (CONTRACTS section 1)."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import uuid
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, date, datetime, time
from decimal import ROUND_HALF_EVEN, Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import duckdb

NY = ZoneInfo("America/New_York")
SOURCES = ("inspections", "violations", "inventory")

UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
RELEASE_ID_RE = re.compile(r"[0-9a-f]{32}")
DIGEST_RE = re.compile(r"[0-9a-f]{64}")
SAFE_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
NULL_TOKEN = "\\N"


# ----------------------------------------------------------------------------- digests and JSON


def canonical(value) -> bytes:
    """Canonical JSON used for every hashed identifier: sorted keys, no spaces, UTF-8."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def json_text(value) -> str:
    return json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def read_json(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


# ----------------------------------------------------------------------------- durable writes


def fsync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write_bytes_atomic(path: Path, data: bytes) -> None:
    """Temporary file in the same directory, fsync, os.replace, fsync the directory."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    with open(tmp, "wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, path)
    fsync_dir(path.parent)


def write_json_atomic(path: Path, value) -> None:
    write_bytes_atomic(path, json_text(value).encode("utf-8"))


def fsync_tree(root: Path) -> None:
    """fsync every file and directory under root (release staging before install)."""
    for folder, _, files in os.walk(root):
        for name in files:
            fd = os.open(os.path.join(folder, name), os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        fsync_dir(Path(folder))


# ----------------------------------------------------------------------------- time


def parse_utc(text: str) -> datetime:
    moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if moment.tzinfo is None:
        raise ValueError(f"timestamp without a time zone: {text!r}")
    return moment.astimezone(UTC)


def utc_text(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def local_midnight_utc(day: date) -> datetime:
    """UTC instant of local midnight (America/New_York) at the start of a civil date."""
    return datetime.combine(day, time(0), NY).astimezone(UTC)


def local_month(moment: datetime) -> str:
    return moment.astimezone(NY).strftime("%Y-%m")


def next_month(month: str) -> str:
    year, number = map(int, month.split("-"))
    return f"{year + number // 12}-{number % 12 + 1:02d}"


def month_bounds(month: str) -> tuple[date, date]:
    start = date.fromisoformat(month + "-01")
    end = date.fromisoformat(next_month(month) + "-01")
    return start, date.fromordinal(end.toordinal() - 1)


# ----------------------------------------------------------------------------- numbers


def quantize(value: Decimal, places: str) -> str:
    """Half-even rounding to a fixed number of places: '0.01' for sums, '0.0001' for means."""
    return str(Decimal(value).quantize(Decimal(places), rounding=ROUND_HALF_EVEN))


def round6(value: float | None) -> float | None:
    """Research metrics: half-even to six decimals."""
    if value is None:
        return None
    return float(Decimal(repr(float(value))).quantize(Decimal("0.000001"), rounding=ROUND_HALF_EVEN))


def canon_name(name: str) -> str:
    """Header canonicalization: lowercase, non-alphanumerics removed."""
    return re.sub(r"[^a-z0-9]", "", name.lower())


# ----------------------------------------------------------------------------- CSV and Parquet


def _cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def csv_bytes(header: Sequence[str], rows: Iterable) -> bytes:
    """Platform CSV: header row, minimal quoting, \\n terminator, empty field for null, no BOM."""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(header)
    for row in rows:
        values = [row.get(column) for column in header] if isinstance(row, Mapping) else list(row)
        writer.writerow([_cell(value) for value in values])
    return buffer.getvalue().encode("utf-8")


def write_csv(path: Path, header: Sequence[str], rows: Iterable) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(csv_bytes(header, rows))


def read_csv_dicts(path: Path) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def connect(path: str | Path = ":memory:") -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(str(path))
    con.execute("SET TimeZone = 'UTC'")
    return con


def sql_quote(text: str) -> str:
    return "'" + str(text).replace("'", "''") + "'"


def write_rows_csv(path: Path, names: Sequence[str], rows: Iterable) -> int:
    """Rows as a temporary CSV with an explicit null token, for loading into DuckDB without Python conversions."""
    count = 0
    with open(path, "w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(names)
        for row in rows:
            values = [row.get(name) for name in names] if isinstance(row, Mapping) else list(row)
            writer.writerow([NULL_TOKEN if value is None else _cell(value) for value in values])
            count += 1
    return count


def typed_select(path: Path, columns: Mapping[str, str]) -> str:
    """SELECT over a write_rows_csv file that casts each column to its DuckDB type."""
    spec = "{" + ", ".join(f"{sql_quote(name)}: 'VARCHAR'" for name in columns) + "}"
    casts = ", ".join(
        f'"{name}"' if kind.upper() == "VARCHAR" else f'CAST("{name}" AS {kind}) AS "{name}"'
        for name, kind in columns.items()
    )
    return (
        f"SELECT {casts} FROM read_csv({sql_quote(str(path))}, header = true, delim = ',', quote = '\"', "
        f"escape = '\"', auto_detect = false, parallel = false, nullstr = {sql_quote(NULL_TOKEN)}, columns = {spec})"
    )


def bulk_insert(
    con: duckdb.DuckDBPyConnection, table: str, columns: Mapping[str, str], rows: Iterable, scratch: Path
) -> int:
    """Insert many rows into a catalog table through a temporary CSV (fast, and no client-side type conversion)."""
    scratch.mkdir(parents=True, exist_ok=True)
    tmp = scratch / f".{table.replace('.', '_')}.{uuid.uuid4().hex}.csv"
    try:
        count = write_rows_csv(tmp, list(columns), rows)
        if count:
            names = ", ".join(f'"{name}"' for name in columns)
            con.execute(f"INSERT INTO {table} ({names}) {typed_select(tmp, columns)}")
        return count
    finally:
        tmp.unlink(missing_ok=True)


def write_parquet(path: Path, columns: Mapping[str, str], rows: Iterable, order_by: str | None = None) -> int:
    """Write rows (dicts or sequences in column order) to Parquet with the given DuckDB types.

    Rows pass through a temporary CSV with an explicit null token, so no Python value has to be
    converted by the DuckDB client (TIMESTAMPTZ values are cast from text in a UTC session).
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.csv")
    con = connect()
    try:
        count = write_rows_csv(tmp, list(columns), rows)
        con.execute("SET threads = 1")
        query = typed_select(tmp, columns) + (f" ORDER BY {order_by}" if order_by else "")
        con.execute(f"COPY ({query}) TO {sql_quote(str(path))} (FORMAT parquet)")
    finally:
        con.close()
        tmp.unlink(missing_ok=True)
    return count


def copy_query_to_parquet(con: duckdb.DuckDBPyConnection, query: str, path: Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    con.execute(f"COPY ({query}) TO {sql_quote(str(path))} (FORMAT parquet)")


def read_parquet_dicts(path: Path, order_by: str | None = None) -> list[dict]:
    """Read a Parquet file as dicts of text values (timestamps as UTC text, decimals as strings)."""
    con = connect()
    try:
        relation = con.execute(f"DESCRIBE SELECT * FROM read_parquet({sql_quote(str(path))})").fetchall()
        selects = []
        for name, kind, *_ in relation:
            if "TIME ZONE" in kind.upper():
                selects.append(f'strftime("{name}", \'%Y-%m-%dT%H:%M:%SZ\') AS "{name}"')
            elif kind.upper().startswith("DECIMAL") or kind.upper() == "DATE":
                selects.append(f'CAST("{name}" AS VARCHAR) AS "{name}"')
            else:
                selects.append(f'"{name}"')
        query = f"SELECT {', '.join(selects)} FROM read_parquet({sql_quote(str(path))})"
        if order_by:
            query += f" ORDER BY {order_by}"
        cursor = con.execute(query)
        header = [item[0] for item in cursor.description]
        return [dict(zip(header, row, strict=True)) for row in cursor.fetchall()]
    finally:
        con.close()
