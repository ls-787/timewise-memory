"""Move LangGraph Item exports through a flat Chroma collection with loss checks."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional, Sequence

SCHEMA = "memorycodec-v1"
MISSING = object()

STAMP = re.compile(
    r"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})(?:\.([0-9]{1,6}))?(Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
)


def utc(stamp: Any) -> str:
    match = STAMP.fullmatch(stamp) if isinstance(stamp, str) else None
    if match is None or match[3] == "-00:00":
        raise ValueError("expected timestamp with seconds and known UTC offset")
    try:
        text = (
            match[1]
            + "."
            + (match[2] or "").ljust(6, "0")
            + match[3].replace("Z", "+00:00")
        )
        parsed = datetime.fromisoformat(text).astimezone(timezone.utc)
    except (OverflowError, ValueError) as exc:
        raise ValueError("timestamp outside supported calendar") from exc
    return parsed.isoformat(timespec="microseconds").replace("+00:00", "Z")


def _keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out = dict(pairs)
    if len(pairs) != len(out):
        raise ValueError("duplicate JSON key")
    return out


def _check(v: Any) -> None:
    if isinstance(v, list):
        for item in v:
            _check(item)
    elif isinstance(v, dict):
        for k, w in v.items():
            if type(k) is not str:
                raise ValueError("need string object keys")
            _check(w)
    elif v is not None and type(v) not in (str, int, bool, float):
        raise ValueError("expected JSON data")


def encoded(v: Any) -> str:
    _check(v)
    return json.dumps(
        v, sort_keys=True, allow_nan=False, ensure_ascii=True, separators=(",", ":")
    )


def read(path: str) -> Any:
    data = json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=_keys)
    encoded(data)
    return data


def digest(v: Any) -> str:
    return hashlib.sha256(encoded(v).encode("ascii")).hexdigest()


def _id(v: Any) -> bool:
    return isinstance(v, str) and bool(v)


def _record(v: Any) -> str:
    if (
        not isinstance(v, dict)
        or not isinstance(v.get("namespace"), list)
        or not v["namespace"]
        or not all(map(_id, v["namespace"]))
        or not _id(v.get("key"))
        or not isinstance(v.get("value"), dict)
    ):
        raise ValueError("invalid item identity or value")
    if utc(v.get("created_at")) > utc(v.get("updated_at")):
        raise ValueError("inverted timestamps")
    return digest([SCHEMA, "id", v["namespace"], v["key"]])


def _parts(pointer: str) -> list[str]:
    if (
        not isinstance(pointer, str)
        or not pointer.startswith("/")
        or re.search(r"~(?![01])", pointer)
    ):
        raise ValueError("expected nonempty JSON Pointer relative to value")
    return [s.replace("~1", "/").replace("~0", "~") for s in pointer.split("/")[1:]]


def _get(v: Any, parts: list[str]) -> Any:
    for part in parts:
        if isinstance(v, dict) and part in v:
            v = v[part]
        elif (
            isinstance(v, list)
            and re.fullmatch(r"0|[1-9][0-9]*", part)
            and int(part) < len(v)
        ):
            v = v[int(part)]
        else:
            return MISSING
    return v


def facet(value: Any = MISSING) -> str:
    """Equality token for one selected JSON scalar. No argument selects missing."""
    if value is MISSING:
        return "m"
    if isinstance(value, (list, dict)):
        raise ValueError("select a scalar path")
    return "v" + encoded(value)


def _schema(fields: dict[str, str], limit: int) -> dict[str, Any]:
    if not isinstance(fields, dict) or type(limit) is not int or limit <= 0:
        raise ValueError("invalid fields or limit")
    for alias, pointer in fields.items():
        if not isinstance(alias, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", alias):
            raise ValueError("invalid facet name")
        _parts(pointer)
    return dict(version=SCHEMA, fields=dict(sorted(fields.items())), limit=limit)


def pack(
    items: list[dict[str, Any]], fields: dict[str, str], limit: int = 2048
) -> dict[str, Any]:
    """Create index rows, an external content map for spills and an integrity manifest."""
    if not isinstance(items, list):
        raise ValueError("expected a list of Item.dict() records")
    schema = _schema(fields, limit)
    stamp = digest(schema)
    side = {}
    signatures = {}
    rows = []
    for v in items:
        key = _record(v)
        if key in signatures:
            raise ValueError("duplicate source identity")
        body = encoded(v)
        h = digest(v)
        meta = {
            "mc_schema": stamp,
            "mc_body": body,
            "mc_hash": h,
            "mc_ns": digest(v["namespace"]),
        }
        for alias, pointer in schema["fields"].items():
            meta["f_" + alias] = facet(_get(v["value"], _parts(pointer)))
        if len(encoded(meta)) > limit:
            meta["mc_body"] = "@"
            if len(encoded(meta)) > limit:
                raise ValueError("facets exceed metadata budget")
            side[h] = json.loads(body)
        signatures[key] = digest(meta)
        rows.append({"id": key, "metadata": meta})
    manifest = dict(schema=schema, signatures=signatures)
    return dict(manifest=manifest, root=digest(manifest), rows=rows, sidecar=side)


def _manifest(bundle: dict[str, Any], root: Optional[str]) -> dict[str, Any]:
    if not isinstance(bundle, dict) or set(bundle) != {
        "manifest",
        "root",
        "rows",
        "sidecar",
    }:
        raise ValueError("invalid bundle")
    m = bundle["manifest"]
    if (
        not isinstance(m, dict)
        or set(m) != {"schema", "signatures"}
        or digest(m) != bundle["root"]
        or (root is not None and bundle["root"] != root)
    ):
        raise ValueError("manifest mismatch")
    s = m["schema"]
    if (
        not isinstance(s, dict)
        or set(s) != {"version", "fields", "limit"}
        or s != _schema(s["fields"], s["limit"])
        or not isinstance(m["signatures"], dict)
    ):
        raise ValueError("invalid schema")
    if not isinstance(bundle["sidecar"], dict):
        raise ValueError("invalid sidecar")
    return m


def reconcile(
    bundle: dict[str, Any], observed: list[dict[str, Any]], root: Optional[str] = None
) -> dict[str, list[str]]:
    """Compare a complete collection export to expected index metadata without reading bodies."""
    expected = _manifest(bundle, root)["signatures"]
    if not isinstance(observed, list):
        raise ValueError("expected rows")
    seen = {}
    for row in observed:
        if (
            not isinstance(row, dict)
            or not _id(row.get("id"))
            or set(row) != {"id", "metadata"}
            or row["id"] in seen
        ):
            raise ValueError("invalid or duplicate row")
        if row["metadata"] is not None and not isinstance(row["metadata"], dict):
            raise ValueError("expected metadata object or explicit null")
        seen[row["id"]] = digest(row["metadata"])
    return dict(
        missing=sorted(expected.keys() - seen.keys()),
        extra=sorted(seen.keys() - expected.keys()),
        changed=sorted(k for k in seen.keys() & expected.keys() if seen[k] != expected[k]),
    )


def unpack(bundle: dict[str, Any], root: Optional[str] = None) -> list[dict[str, Any]]:
    """Verify a whole snapshot and return source records in stable storage ID order."""
    m = _manifest(bundle, root)
    s = m["schema"]
    rows = bundle["rows"]
    if any(reconcile(bundle, rows, root).values()):
        raise ValueError("snapshot rows differ from manifest")
    records = []
    for row in sorted(rows, key=lambda r: r["id"]):
        meta = row["metadata"]
        if (
            not isinstance(meta, dict)
            or not isinstance(meta.get("mc_body"), str)
            or not _id(meta.get("mc_hash"))
        ):
            raise ValueError("invalid metadata")
        body = meta["mc_body"]
        v = (
            bundle["sidecar"].get(meta["mc_hash"])
            if body == "@"
            else json.loads(body, object_pairs_hook=_keys)
        )
        if _record(v) != row["id"] or digest(v) != meta["mc_hash"]:
            raise ValueError("record content or identity mismatch")
        records.append(v)
    rebuilt = pack(records, s["fields"], s["limit"])
    if rebuilt["root"] != bundle["root"] or set(rebuilt["sidecar"]) != set(
        bundle["sidecar"]
    ):
        raise ValueError("noncanonical projection or orphaned sidecar")
    return records


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("command", choices=["pack", "unpack", "reconcile", "repack"])
    p.add_argument("file")
    p.add_argument("--fields", help="JSON file mapping short facet names to JSON Pointers")
    p.add_argument("--limit", type=int, default=2048)
    p.add_argument("--rows", help="complete observed list of id and metadata pairs")
    p.add_argument("--root", help="expected manifest digest")
    a = p.parse_args(argv)
    try:
        data = read(a.file)
        if a.command in ("pack", "repack"):
            if a.rows or (a.command == "pack" and a.root is not None):
                p.error("unexpected rows or root")
            items = data if a.command == "pack" else unpack(data, a.root)
            result: Any = pack(items, read(a.fields) if a.fields else {}, a.limit)
        elif a.command == "unpack":
            if a.rows or a.fields:
                p.error("expect bundle and optional root")
            result = unpack(data, a.root)
        else:
            if not a.rows or a.fields:
                p.error("supply --rows with observed rows")
            result = reconcile(data, read(a.rows), a.root)
        print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))
        return int(a.command == "reconcile" and any(result.values()))
    except (ValueError, OSError, RecursionError) as exc:
        p.error(str(exc))


def _entry() -> int:
    """Run the sample from source or from the installed wheel, independent of cwd."""
    import sys
    from pathlib import Path

    if sys.argv[1:] != ["--demo"]:
        if sys.argv[1:] in (["--help"], ["-h"]):
            print("Run the bundled example with memorycodec --demo.")
        return main()
    samples = Path(__file__).resolve().parent
    if (
        not (samples / "example-fields.json").is_file()
        or not (samples / "pyproject.toml").is_file()
    ):
        from importlib.metadata import distribution

        dist = distribution("ls787-memorycodec")
        suffix = "share/ls787/memorycodec/example-fields.json"
        match = next((f for f in dist.files or [] if f.as_posix().endswith(suffix)), None)
        if match is None:
            raise SystemExit(
                "Demo data unavailable. Install a wheel or use the source directory."
            )
        samples = Path(str(dist.locate_file(match))).parent
    return main(
        [
            "pack",
            str(samples / "example.json"),
            "--fields",
            str(samples / "example-fields.json"),
            "--limit",
            "400",
        ]
    )


if __name__ == "__main__":
    raise SystemExit(_entry())
