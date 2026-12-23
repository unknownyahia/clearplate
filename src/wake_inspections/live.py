"""Live capture (CONTRACTS sections 3 and 5): one bounded three-source capture from Wake County's open data.

For each feed: query the feature layer's count (returnCountOnly) immediately before and after the pull, with a
byte limit. The default pull pages the layer itself (``layer_query``); ``hub_csv`` streams the Hub's CSV
export instead. The capture becomes an observed input manifest that the replay build path processes;
``input_manifest.json`` is written into the run's receipt folder so the capture can be replayed, and
``live_capture.json`` records what each layer declared (fields, page limit, date time reference, id count).

Date fields are epoch milliseconds. A layer's ``dateFieldsTimeReference`` says which clock they are wall
times in: the county's layers declare Eastern Standard Time without daylight saving (Etc/GMT+5), and every
value is 05:00 UTC, i.e. a local midnight. Dates are rendered in that declared reference in the
``YYYY/MM/DD HH:MM:SS+00`` form of the county's CSV exports, so a midnight arrives as ``00:00:00+00`` and passes
the event-date rule, while any value that is not a local midnight keeps its time and is quarantined as
``INVALID_EVENT_DATE`` rather than silently truncated.
"""

from __future__ import annotations

import csv
import http.client
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timezone, tzinfo
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import __version__
from .errors import EXIT_REJECTED, CommandError
from .hooks import Hooks
from .manifest import DEFAULT_POLICY, InputManifest, manifest_document, parse_manifest
from .sources import MEMBER_LIMIT
from .util import SOURCES, read_json, sha256_file, utc_text, write_json_atomic
from .workspace import RunReceipt, Workspace

HUB = "https://data-wake.opendata.arcgis.com/api/download/v1/items"
LAYERS = "https://maps.wake.gov/arcgis/rest/services/Inspections/RestaurantInspectionsOpenData/MapServer"
DEFAULT_CONTRACT = {
    "feeds": {
        "inspections": {"download": f"{HUB}/ebe3ae7f76954fad81411612d7c4fb17/csv?layers=1", "layer": f"{LAYERS}/1"},
        "violations": {"download": f"{HUB}/9b04d0c39abd4e049cbd4656a0a04ba3/csv?layers=2", "layer": f"{LAYERS}/2"},
        "inventory": {"download": f"{HUB}/124c2187da8c41c59bde04fa67eb2872/csv?layers=0", "layer": f"{LAYERS}/0"},
    },
    # layer_query pages the county's own feature layer (the paged-query fallback of CONTRACTS section 5).
    # The first live capture on 2026-12-22 measured the Hub CSV exports against their layers: 81,528
    # inspection rows against a layer count of 83,080 (the export stops at 2026-09-14; the layer runs to
    # 2026-12-18), 315,059 violation rows against 318,195 and 4,192 restaurants against 4,191. A Hub
    # download cannot be count-corroborated, so it is not the default; hub_csv stays available here.
    "capture_mode": "layer_query",
    "page_size": 2000,
    # Pages are OBJECTID ranges taken from one returnIdsOnly list, so they can be fetched side by side.
    # Three at a time keeps the full pull to a few minutes without leaning on the county's server.
    "parallel_requests": 3,
    # Every source starts in snapshot_local; Step 5 promotes a key mode with evidence (section 7).
    "key_modes": {"inspections": "snapshot_local", "inventory": "facility_id", "violations": "snapshot_local"},
    "policy_versions": DEFAULT_POLICY,
    "retries_when_count_moves": 1,
    # Each HTTP request (a count, a layer page, a download) is tried this many times, waiting
    # backoff_seconds, then twice that, before the source is SOURCE_UNREACHABLE. The first live capture
    # lost a connection (reset by peer) after 150 pages, so a single attempt is not enough.
    "request_attempts": 4,
    "backoff_seconds": 2,
    "timeout_seconds": 120,
}
RETRYABLE_HTTP = frozenset({408, 429, 500, 502, 503, 504})
USER_AGENT = f"ClearPlate/{__version__} (wake-inspections research platform)"


class TransportError(Exception):
    def __init__(self, reason_code: str, message: str) -> None:
        super().__init__(message)
        self.reason_code = reason_code


class LimitExceeded(TransportError):
    pass


class _Transient(Exception):
    """A failure worth another attempt: a dropped connection, a timeout, a busy server or a cut-off body."""


class UrllibTransport:
    """HTTPS through the standard library (honours HTTPS_PROXY), following redirects. Every request is retried
    with exponential backoff; a body that is cut off part way counts as a failed attempt, never as data."""

    def __init__(self, timeout: float, attempts: int = 4, backoff: float = 2.0, sleep=time.sleep) -> None:
        self.details: dict[str, dict] = {}
        self.timeout = timeout
        self.attempts = max(1, int(attempts))
        self.backoff = float(backoff)
        self.sleep = sleep

    def _attempts(self, url: str):
        """Yield attempt numbers, sleeping before every retry; the caller breaks out on success."""
        for attempt in range(self.attempts):
            if attempt:
                self.sleep(min(60.0, self.backoff * 2 ** (attempt - 1)))
            yield attempt

    @staticmethod
    def _request(url: str):
        return urllib.request.Request(url, headers={"User-Agent": USER_AGENT})

    def _read(self, url: str) -> bytes:
        try:
            with urllib.request.urlopen(self._request(url), timeout=self.timeout) as response:  # noqa: S310
                return response.read()
        except urllib.error.HTTPError as exc:
            if exc.code in RETRYABLE_HTTP:
                raise _Transient(f"HTTP {exc.code}") from exc
            raise TransportError("SOURCE_HTTP_ERROR", f"{url}: HTTP {exc.code}") from exc
        except (urllib.error.URLError, http.client.HTTPException, TimeoutError, OSError) as exc:
            raise _Transient(f"{type(exc).__name__}: {exc}") from exc

    def get_json(self, url: str) -> dict:
        problem = "no attempt"
        for _ in self._attempts(url):
            try:
                document = json.loads(self._read(url).decode("utf-8"))
            except _Transient as exc:
                problem = str(exc)
                continue
            except (UnicodeDecodeError, ValueError) as exc:
                problem = f"unreadable JSON ({exc})"
                continue
            error = document.get("error") if isinstance(document, dict) else None
            if error:
                code = error.get("code") if isinstance(error, dict) else None
                if code in RETRYABLE_HTTP:
                    problem = f"service error {code}"
                    continue
                raise TransportError("SOURCE_HTTP_ERROR", f"{url}: {str(error)[:200]}")
            return document
        raise TransportError("SOURCE_UNREACHABLE", f"{url}: {problem} after {self.attempts} attempts")

    def count(self, layer: str) -> int:
        query = urllib.parse.urlencode({"where": "1=1", "returnCountOnly": "true", "f": "json"})
        document = self.get_json(f"{layer}/query?{query}")
        if "count" not in document:
            raise TransportError("SOURCE_COUNT_UNAVAILABLE", f"{layer}: {str(document)[:200]}")
        return int(document["count"])

    def query_csv(self, layer: str, target: Path, limit: int, page_size: int, workers: int = 1) -> int:
        """Write the layer's attributes as CSV in field order, OBJECTID ascending.

        One returnIdsOnly request lists every OBJECTID; the sorted list is cut into ranges of at most
        page_size ids, so no range can exceed the layer's maxRecordCount, and up to ``workers`` ranges are
        fetched at a time. Rows are written in range order whatever order the responses arrive in.
        """
        meta = self.get_json(f"{layer}?f=json")
        fields = [
            f
            for f in meta["fields"]
            if f["type"] not in ("esriFieldTypeGeometry", "esriFieldTypeBlob", "esriFieldTypeRaster")
        ]
        names = [f["name"] for f in fields]
        kinds = {f["name"]: f["type"] for f in fields}
        oid = next(f["name"] for f in fields if f["type"] == "esriFieldTypeOID")
        zone = date_zone(meta)
        page_size = max(1, min(page_size, int(meta.get("maxRecordCount") or page_size)))
        listing = self.get_json(
            f"{layer}/query?" + urllib.parse.urlencode({"where": "1=1", "returnIdsOnly": "true", "f": "json"})
        )
        ids = sorted(int(value) for value in listing.get("objectIds") or [])
        ranges = [(ids[i], ids[min(i + page_size, len(ids)) - 1]) for i in range(0, len(ids), page_size)]
        self.details[layer] = {
            "layer_name": meta.get("name"),
            "fields": [[f["name"], f["type"]] for f in fields],
            "object_id_field": oid,
            "max_record_count": meta.get("maxRecordCount"),
            "page_size": page_size,
            "date_fields_time_reference": meta.get("dateFieldsTimeReference"),
            "date_rendering": str(zone),
            "object_ids": len(ids),
            "object_id_min": ids[0] if ids else None,
            "object_id_max": ids[-1] if ids else None,
            "ranges": len(ranges),
            "parallel_requests": workers,
        }

        def fetch(bounds: tuple[int, int]) -> list[dict]:
            low, high = bounds
            document = self.get_json(
                f"{layer}/query?"
                + urllib.parse.urlencode(
                    {
                        "where": f"{oid} >= {low} AND {oid} <= {high}",
                        "outFields": ",".join(names),
                        "orderByFields": f"{oid} ASC",
                        "resultRecordCount": page_size,
                        "returnGeometry": "false",
                        "f": "json",
                    }
                )
            )
            if document.get("exceededTransferLimit"):
                raise TransportError("SOURCE_PAGING_ERROR", f"{layer}: range {low}-{high} exceeded the transfer limit")
            return document.get("features", [])

        pool = ThreadPoolExecutor(max_workers=max(1, workers))
        try:
            with open(target, "w", encoding="utf-8", newline="") as stream:
                writer = csv.writer(stream, lineterminator="\n")
                writer.writerow(names)
                for features in pool.map(fetch, ranges):
                    for feature in features:
                        attributes = feature["attributes"]
                        writer.writerow([layer_text(attributes.get(name), kinds[name], zone) for name in names])
                    if stream.tell() > limit:
                        raise LimitExceeded("SOURCE_BYTE_LIMIT", f"{layer}: more than {limit} bytes")
        finally:
            pool.shutdown(wait=True, cancel_futures=True)
        return target.stat().st_size

    def download(self, url: str, target: Path, limit: int) -> int:
        """Stream a file to disk; a download cut off part way starts again from the beginning."""
        problem = "no attempt"
        for _ in self._attempts(url):
            total = 0
            try:
                with (
                    urllib.request.urlopen(self._request(url), timeout=self.timeout) as response,
                    open(target, "wb") as stream,
                ):  # noqa: S310 - fixed https endpoints
                    while True:
                        chunk = response.read(1 << 20)
                        if not chunk:
                            break
                        total += len(chunk)
                        if total > limit:
                            raise LimitExceeded("SOURCE_BYTE_LIMIT", f"{url}: more than {limit} bytes")
                        stream.write(chunk)
                return total
            except urllib.error.HTTPError as exc:
                if exc.code not in RETRYABLE_HTTP:
                    raise TransportError("SOURCE_HTTP_ERROR", f"{url}: HTTP {exc.code}") from exc
                problem = f"HTTP {exc.code}"
            except TransportError:
                raise
            except (urllib.error.URLError, http.client.HTTPException, TimeoutError, OSError) as exc:
                problem = f"{type(exc).__name__}: {exc}"
        raise TransportError("SOURCE_UNREACHABLE", f"{url}: {problem} after {self.attempts} attempts")


class FolderTransport:
    """Test double (WAKE_TEST_HOOKS=1 and WAKE_FAKE_LIVE=DIR): serves DIR/<source>.csv and DIR/counts.json.

    counts.json maps each source to [count_before, count_after]; errors.json maps a source to a reason code
    to raise (for example SOURCE_UNREACHABLE for a timeout).
    """

    def __init__(self, folder: Path) -> None:
        self.details: dict[str, dict] = {}
        self.folder = folder
        self.counts = read_json(folder / "counts.json") if (folder / "counts.json").is_file() else {}
        self.errors = read_json(folder / "errors.json") if (folder / "errors.json").is_file() else {}
        self.calls: dict[str, int] = {}

    def _source(self, url: str) -> str:
        for source, feed in DEFAULT_CONTRACT["feeds"].items():
            if url in (feed["download"], feed["layer"]):
                return source
        raise TransportError("SOURCE_UNREACHABLE", f"no fake for {url}")

    def count(self, layer: str) -> int:
        source = self._source(layer)
        if source in self.errors:
            raise TransportError(self.errors[source], f"fake error for {source}")
        index = self.calls.get(source, 0)
        self.calls[source] = index + 1
        values = self.counts.get(source)
        if values is None:
            raise TransportError("SOURCE_COUNT_UNAVAILABLE", f"no fake count for {source}")
        return int(values[min(index, len(values) - 1)])

    def query_csv(self, layer: str, target: Path, limit: int, page_size: int, workers: int = 1) -> int:
        return self.download(layer, target, limit)

    def download(self, url: str, target: Path, limit: int) -> int:
        source = self._source(url)
        if source in self.errors:
            raise TransportError(self.errors[source], f"fake error for {source}")
        payload = (self.folder / f"{source}.csv").read_bytes()
        if len(payload) > limit:
            raise LimitExceeded("SOURCE_BYTE_LIMIT", f"{source}: more than {limit} bytes")
        target.write_bytes(payload)
        return len(payload)


@dataclass
class Capture:
    source: str
    path: Path
    bytes: int
    payload_sha256: str
    count_before: int | None
    count_after: int | None
    method: str
    received_at_utc: str
    snapshot_id: str


def source_contract(ws: Workspace) -> dict:
    """private/source_contract.json overrides the defaults once Step 5 records its decisions."""
    path = ws.private / "source_contract.json"
    contract = json.loads(json.dumps(DEFAULT_CONTRACT))
    if path.is_file():
        override = read_json(path)
        for key, value in override.items():
            if isinstance(value, dict) and isinstance(contract.get(key), dict):
                contract[key].update(value)
            else:
                contract[key] = value
    return contract


def transport_for(hooks: Hooks, contract: dict):
    fake = os.environ.get("WAKE_FAKE_LIVE")
    if fake and os.environ.get("WAKE_TEST_HOOKS") == "1":
        return FolderTransport(Path(fake))
    return UrllibTransport(
        float(contract["timeout_seconds"]),
        int(contract.get("request_attempts", 4)),
        float(contract.get("backoff_seconds", 2)),
    )


def date_zone(meta: dict) -> tzinfo:
    """The clock a layer's date values are wall times in: its dateFieldsTimeReference, else UTC.

    ``respectsDaylightSaving: false`` means the zone's standard offset all year.
    """
    reference = meta.get("dateFieldsTimeReference") or {}
    name = reference.get("timeZoneIANA")
    if not name:
        return UTC
    try:
        zone = ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise TransportError("SOURCE_TIME_REFERENCE_UNKNOWN", f"unknown time zone {name!r}") from exc
    if reference.get("respectsDaylightSaving", True):
        return zone
    probe = datetime(2001, 1, 15, 12)
    return timezone(zone.utcoffset(probe) - zone.dst(probe))


def layer_text(value, kind: str, zone: tzinfo = UTC) -> str:
    """Render a layer attribute the way the county's CSV export does (dates as wall time in ``zone``)."""
    if value is None:
        return ""
    if kind == "esriFieldTypeDate":
        moment = datetime.fromtimestamp(value / 1000, tz=zone)
        return moment.strftime("%Y/%m/%d %H:%M:%S+00")
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else repr(value)
    return str(value)


def capture_source(
    transport,
    source: str,
    feed: dict,
    folder: Path,
    hooks: Hooks,
    retries: int,
    mode: str = "hub_csv",
    page_size: int = 2000,
    workers: int = 1,
) -> Capture:
    target = folder / f"{source}.csv"
    for attempt in range(retries + 1):
        method = "arcgis_layer_count"
        try:
            before = transport.count(feed["layer"])
        except TransportError:
            before, method = None, "none"
        if mode == "layer_query":
            size = transport.query_csv(feed["layer"], target, MEMBER_LIMIT, page_size, workers)
        else:
            size = transport.download(feed["download"], target, MEMBER_LIMIT)
        received = utc_text(hooks.now())
        after = None
        if method != "none":
            try:
                after = transport.count(feed["layer"])
            except TransportError:
                before, method = None, "none"
        if method == "none" or before == after or attempt == retries:
            return Capture(
                source, target, size, sha256_file(target), before, after, method, received, str(uuid.uuid4())
            )
        time.sleep(0 if hooks.clock else 5)
    raise AssertionError("unreachable")


def capture(ws: Workspace, receipt: RunReceipt, hooks: Hooks, clock: str) -> InputManifest:
    """Capture the three feeds into staging and return an observed manifest for the replay build path."""
    contract = source_contract(ws)
    transport = transport_for(hooks, contract)
    folder = ws.staging(receipt.run_id) / "live"
    folder.mkdir(parents=True, exist_ok=True)
    captures, failures = {}, {}
    for source in SOURCES:
        try:
            captures[source] = capture_source(
                transport,
                source,
                contract["feeds"][source],
                folder,
                hooks,
                int(contract["retries_when_count_moves"]),
                contract.get("capture_mode", "hub_csv"),
                int(contract.get("page_size", 2000)),
                int(contract.get("parallel_requests", 1)),
            )
        except TransportError as error:
            failures[source] = error
    pull_id = f"live-{clock}"
    write_json_atomic(
        receipt.folder / "live_capture.json",
        {
            "schema_version": 1,
            "run_id": receipt.run_id,
            "pull_id": pull_id,
            "capture_mode": contract.get("capture_mode", "hub_csv"),
            "sources": {
                source: {
                    "layer": contract["feeds"][source]["layer"],
                    "download": contract["feeds"][source]["download"],
                    "count_before": captures[source].count_before if source in captures else None,
                    "count_after": captures[source].count_after if source in captures else None,
                    "bytes": captures[source].bytes if source in captures else None,
                    "layer_details": transport.details.get(contract["feeds"][source]["layer"]),
                    "error": {"reason_code": failures[source].reason_code, "message": str(failures[source])}
                    if source in failures
                    else None,
                }
                for source in SOURCES
            },
        },
    )
    if failures:
        for source in SOURCES:
            error = failures.get(source)
            item = captures.get(source)
            write_json_atomic(
                receipt.folder / "sources" / f"{source}.json",
                {
                    "schema_version": 1,
                    "run_id": receipt.run_id,
                    "source": source,
                    "attempt": 1,
                    "status": "REJECTED" if error else "ACCEPTED_NOT_USED",
                    "reason_code": error.reason_code if error else None,
                    "snapshot_id": item.snapshot_id if item else None,
                    "pull_id": pull_id,
                    "payload_sha256": item.payload_sha256 if item else None,
                    "bytes": item.bytes if item else None,
                    "parsed_rows": None,
                    "loaded_rows": None,
                    "count_before": item.count_before if item else None,
                    "count_after": item.count_after if item else None,
                    "completeness_level": None,
                    "received_at_utc": item.received_at_utc if item else None,
                    "accepted_at_utc": None,
                    "raw_path": None,
                    "new_observation": False,
                    "message": str(error) if error else None,
                },
            )
        first = next(iter(failures.values()))
        raise CommandError(EXIT_REJECTED, first.reason_code, f"live capture failed: {first}")
    members = [
        {
            "bytes": item.bytes,
            "corroboration": {
                "count_after": item.count_after,
                "count_before": item.count_before,
                "method": item.method,
            },
            "file": item.path.name,
            "payload_sha256": item.payload_sha256,
            "received_at_utc": item.received_at_utc,
            "snapshot_id": item.snapshot_id,
            "source": source,
        }
        for source, item in captures.items()
    ]
    document = manifest_document(
        "observed", contract["key_modes"], contract["policy_versions"], [{"members": members, "pull_id": pull_id}]
    )
    write_json_atomic(folder / "input_manifest.json", document)
    return parse_manifest(document, folder, folder / "input_manifest.json", None)


def write_replay_manifest(ws: Workspace, receipt: RunReceipt, manifest: InputManifest) -> None:
    """input_manifest.json in the receipt folder, with file paths into the raw store (or the rejected bytes)."""
    sets = []
    for snapshot_set in manifest.snapshot_sets:
        members = []
        for source in SOURCES:
            member = snapshot_set.members[source]
            raw = ws.raw_path(member.payload_sha256)
            kept = raw if raw.is_file() else receipt.folder / "rejected" / f"{source}.csv"
            members.append(
                {
                    "bytes": member.bytes,
                    "corroboration": member.corroboration,
                    "file": os.path.relpath(kept, receipt.folder),
                    "payload_sha256": member.payload_sha256,
                    "received_at_utc": member.received_at_utc,
                    "snapshot_id": member.snapshot_id,
                    "source": source,
                }
            )
        sets.append({"members": members, "pull_id": snapshot_set.pull_id})
    write_json_atomic(
        receipt.folder / "input_manifest.json",
        manifest_document(manifest.data_class, manifest.key_modes, manifest.policy_versions, sets),
    )
