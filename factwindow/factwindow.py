"""A local, append-only bitemporal ledger for agent facts and corrections."""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional, Sequence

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


def label(obj: Any, field: str) -> str:
    if not isinstance(obj, str) or not obj.strip() or "\0" in obj:
        raise ValueError(f"invalid {field}")
    return obj


def canonical(value: Any) -> str:
    try:
        return json.dumps(
            value, sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(",", ":")
        )
    except (TypeError, ValueError) as exc:
        raise ValueError("expected finite JSON") from exc


@dataclass(frozen=True)
class Key:
    scope: str
    subject: str
    relation: str

    def __post_init__(self) -> None:
        for k, v in vars(self).items():
            label(v, k)

    @classmethod
    def from_mapping(cls, obj: Mapping[str, Any]) -> Key:
        return cls(obj.get("scope", ""), obj.get("subject", ""), obj.get("relation", ""))


def normalize(obj: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(obj, Mapping):
        raise ValueError("event must be an object")
    key = Key.from_mapping(obj)
    common = {"scope", "subject", "relation", "claim", "event", "known", "op", "source"}
    row = dict(
        **vars(key),
        event=label(obj.get("event"), "event"),
        claim=label(obj.get("claim"), "claim"),
        known=utc(obj.get("known")),
        op=obj.get("op"),
    )
    if "source" in obj:
        row["source"] = label(obj["source"], "source")
    if row["op"] == "assert":
        if set(obj) - common - {"since", "until", "value"} or "value" not in obj:
            raise ValueError("assertion needs a value and only supported fields")
        start = utc(obj.get("since"))
        stop = utc(obj["until"]) if obj.get("until") is not None else None
        if stop is not None and stop <= start:
            raise ValueError("empty or reversed validity interval")
        row.update(since=start, until=stop, value=json.loads(canonical(obj["value"])))
    elif row["op"] != "withdraw" or set(obj) - common:
        raise ValueError("expected assert or a value-free withdraw event")
    return row


def edge_events(edge: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Map a dated Graphiti entity edge snapshot to its two exported intervals."""
    if not isinstance(edge, Mapping):
        raise ValueError("expected serialized EntityEdge")
    uid = label(edge.get("uuid"), "edge uuid")
    base = dict(
        scope=edge.get("group_id"),
        subject=edge.get("source_node_uuid"),
        relation=edge.get("name"),
        claim=uid,
    )
    asserted = normalize(
        dict(
            **base,
            event=uid + "/create",
            op="assert",
            known=edge.get("created_at"),
            since=edge.get("valid_at"),
            until=edge.get("invalid_at"),
            value=label(edge.get("target_node_uuid"), "target"),
        )
    )
    result = [asserted]
    if edge.get("expired_at") is not None:
        end = utc(edge["expired_at"])
        if end <= asserted["known"]:
            raise ValueError("empty or reversed record interval")
        result.append(
            normalize(dict(**base, event=uid + "/expire", op="withdraw", known=end))
        )
    return result


def describe(rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    active = sorted(rows, key=lambda x: x["claim"])
    distinct = len({canonical(r["value"]) for r in active})
    return dict(
        status="absent" if not active else ("consistent" if distinct == 1 else "conflict"),
        claims=active,
    )


class Ledger:
    """One SQLite connection per worker. Event IDs are unique within a scope."""

    def __init__(self, path: str = ":memory:", *, readonly: bool = False):
        if readonly:
            uri = Path(path).resolve().as_uri() + "?mode=ro"
            self._db = sqlite3.connect(uri, isolation_level=None, uri=True, timeout=5)
            try:
                self._db.execute("SELECT payload FROM factwindow_v1 LIMIT 0")
            except sqlite3.Error:
                self._db.close()
                raise
            return
        self._db = sqlite3.connect(path, isolation_level=None, timeout=5)
        self._db.execute("""CREATE TABLE IF NOT EXISTS factwindow_v1(
            scope TEXT NOT NULL, subject TEXT NOT NULL, relation TEXT NOT NULL,
            claim TEXT NOT NULL, known TEXT NOT NULL, event TEXT NOT NULL,
            payload TEXT NOT NULL, PRIMARY KEY(scope,event),
            UNIQUE(scope,subject,relation,claim,known))""")

    def close(self) -> None:
        self._db.close()

    def __enter__(self) -> Ledger:
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()

    def append(self, events: Iterable[Mapping[str, Any]]) -> dict[str, int]:
        """Serialize writers, allow idempotent replay, roll back the whole batch on ambiguity."""
        added = duplicates = 0
        self._db.execute("BEGIN IMMEDIATE")
        try:
            for raw in events:
                obj = normalize(raw)
                payload = canonical(obj)
                previous = self._db.execute(
                    "SELECT payload FROM factwindow_v1 WHERE scope=? AND event=?",
                    (obj["scope"], obj["event"]),
                ).fetchone()
                if previous:
                    if previous[0] != payload:
                        raise ValueError("event ID reused with different content")
                    duplicates += 1
                    continue
                try:
                    self._db.execute(
                        "INSERT INTO factwindow_v1 VALUES(?,?,?,?,?,?,?)",
                        (
                            *(
                                obj[k]
                                for k in (
                                    "scope",
                                    "subject",
                                    "relation",
                                    "claim",
                                    "known",
                                    "event",
                                )
                            ),
                            payload,
                        ),
                    )
                except sqlite3.IntegrityError as exc:
                    raise ValueError(
                        "simultaneous revisions for one claim are ambiguous"
                    ) from exc
                added += 1
            self._db.execute("COMMIT")
        except BaseException:
            if self._db.in_transaction:
                self._db.execute("ROLLBACK")
            raise
        return dict(added=added, duplicates=duplicates)

    def snapshot(self, key: Key, known: str) -> list[dict[str, Any]]:
        """Return the last recorded revision per claim as of a knowledge cutoff."""
        rows = self._db.execute(
            """SELECT claim,payload FROM factwindow_v1
            WHERE scope=? AND subject=? AND relation=? AND known<=?
            ORDER BY claim,known DESC""",
            (key.scope, key.subject, key.relation, utc(known)),
        )
        latest = {}
        for claim, payload in rows:
            if claim not in latest:
                latest[claim] = json.loads(payload)
        return list(latest.values())

    def at(
        self, key: Key, *, effective: str, known: str, explain: bool = False
    ) -> dict[str, Any]:
        valid = utc(effective)
        cutoff = utc(known)
        included = []
        excluded = []
        for r in self.snapshot(key, cutoff):
            reason = (
                "withdrawn"
                if r["op"] == "withdraw"
                else (
                    "future"
                    if r["since"] > valid
                    else ("ended" if r["until"] and valid >= r["until"] else None)
                )
            )
            if reason:
                excluded.append(dict(event=r["event"], claim=r["claim"], reason=reason))
            else:
                included.append(r)
        result = dict(**vars(key), effective=valid, known=cutoff, **describe(included))
        if explain:
            result["excluded"] = excluded
        return result

    def timeline(
        self, key: Key, *, start: str, stop: str, known: str
    ) -> list[dict[str, Any]]:
        """Partition a half-open effective interval, including gaps and conflicting claims."""
        start, stop = utc(start), utc(stop)
        if start >= stop:
            raise ValueError("empty or reversed timeline")
        starts: dict[str, list[dict[str, Any]]] = defaultdict(list)
        ends: dict[str, list[str]] = defaultdict(list)
        for r in self.snapshot(key, known):
            if r["op"] == "withdraw":
                continue
            left = max(start, r["since"])
            right = min(stop, r["until"] or stop)
            if left < right:
                starts[left].append(r)
                ends[right].append(r["claim"])
        points = sorted({start, stop, *starts, *ends})
        active: dict[str, dict[str, Any]] = {}
        ranges = []
        for t, nxt in zip(points, points[1:]):
            for k in ends[t]:
                del active[k]
            for r in starts[t]:
                active[r["claim"]] = r
            ranges.append(dict(start=t, stop=nxt, **describe(active.values())))
        return ranges


def query(ledger: Ledger, req: Mapping[str, Any]) -> Any:
    if not isinstance(req, Mapping):
        raise ValueError("expected a query object")
    key = Key.from_mapping(req)
    fields = set(req) - {"scope", "subject", "relation", "known"}
    cutoff = utc(req.get("known"))
    if fields == {"effective"}:
        return ledger.at(key, effective=req["effective"], known=cutoff, explain=True)
    if fields == {"start", "stop"}:
        return ledger.timeline(key, start=req["start"], stop=req["stop"], known=cutoff)
    raise ValueError("supply either effective or start and stop")


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    demo = sub.add_parser("replay", help="apply a JSON bundle in memory")
    demo.add_argument("file")
    add = sub.add_parser("append", help="atomically append a JSONL batch")
    add.add_argument("database")
    add.add_argument("file")
    add.add_argument(
        "--edges", action="store_true", help="load dated Graphiti edge snapshots"
    )
    ask = sub.add_parser("query", help="look up a point or interval from a JSON request")
    ask.add_argument("database")
    ask.add_argument("file")
    args = p.parse_args(argv)
    try:
        with open(args.file, encoding="utf-8") as f:
            with Ledger(
                getattr(args, "database", ":memory:"), readonly=args.command == "query"
            ) as db:
                if args.command == "append":

                    def inputs() -> Iterable[Mapping[str, Any]]:
                        for line in f:
                            if line.strip():
                                obj = json.loads(line)
                                if args.edges:
                                    yield from edge_events(obj)
                                else:
                                    yield obj

                    result: Any = db.append(inputs())
                elif args.command == "query":
                    result = query(db, json.load(f))
                else:
                    cfg = json.load(f)
                    if (
                        not isinstance(cfg, dict)
                        or set(cfg) != {"events", "queries"}
                        or not all(isinstance(v, list) for v in cfg.values())
                    ):
                        raise ValueError("expected events and queries arrays")
                    db.append(cfg["events"])
                    result = [query(db, q) for q in cfg["queries"]]
        print(json.dumps(result, indent=2, allow_nan=False))
    except (ValueError, OSError, sqlite3.Error) as exc:
        p.error(str(exc))
    return 0


def _entry() -> int:
    """Run the sample from source or from the installed wheel, independent of cwd."""
    import sys
    from pathlib import Path

    if sys.argv[1:] != ["--demo"]:
        if sys.argv[1:] in (["--help"], ["-h"]):
            print("Run the bundled example with factwindow --demo.")
        return main()
    samples = Path(__file__).resolve().parent
    if (
        not (samples / "example.json").is_file()
        or not (samples / "pyproject.toml").is_file()
    ):
        from importlib.metadata import distribution

        dist = distribution("ls787-factwindow")
        suffix = "share/ls787/factwindow/example.json"
        match = next((f for f in dist.files or [] if f.as_posix().endswith(suffix)), None)
        if match is None:
            raise SystemExit(
                "Demo data unavailable. Install a wheel or use the source directory."
            )
        samples = Path(str(dist.locate_file(match))).parent
    return main(["replay", str(samples / "example.json")])


if __name__ == "__main__":
    raise SystemExit(_entry())
