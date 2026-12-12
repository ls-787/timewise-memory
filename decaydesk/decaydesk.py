"""Replay store TTL policies, mixed refresh batches and delayed physical deletion."""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional, Sequence

Key = tuple[str, str]


def _time(value: Any, positive: bool = False) -> int:
    if type(value) is not int or value < int(positive):
        raise ValueError("invalid tick, size or duration")
    return int(value)


def _key(rec: dict[str, Any]) -> Key:
    for k in ("scope", "key"):
        if not isinstance(rec.get(k), str) or not rec[k]:
            raise ValueError("require scope and key")
    return rec["scope"], rec["key"]


def split_batch(items: list[dict[str, Any]]) -> list[list[int]]:
    """Smallest partition with uniform refresh per scope within each batch."""
    if not isinstance(items, list) or not items:
        raise ValueError("empty batch")
    seen = set()
    first: dict[str, bool] = {}
    bins: list[list[int]] = [[], []]
    for i, r in enumerate(items):
        if (
            not isinstance(r, dict)
            or set(r) != {"scope", "key", "refresh"}
            or type(r["refresh"]) is not bool
        ):
            raise ValueError("need a scope, key and explicit refresh flag")
        key = _key(r)
        if key in seen:
            raise ValueError("repeated key in simultaneous reads")
        seen.add(key)
        preference = first.setdefault(key[0], r["refresh"])
        bins[int(preference != r["refresh"])].append(i)
    return [b for b in bins if b]


@dataclass
class Entry:
    written: int
    touched: int
    ttl: int
    end: int
    size: int

    def close(self, t: int, sweep: int, counters: dict[str, int]) -> bool:
        # Strict comparison for the periodic physical sweep, even on a tick boundary.
        freed = (self.end // sweep + 1) * sweep
        stop = min(t, freed)
        counters["resident_byte_ticks"] += (stop - self.touched) * self.size
        counters["expired_byte_ticks"] += (
            max(0, stop - max(self.touched, self.end)) * self.size
        )
        self.touched = t
        if t >= freed:
            counters["evictions"] += 1
            return True
        return False


def replay(
    trace: dict[str, Any],
    *,
    visibility: str = "strict",
    refresh: str = "item",
    max_age: Optional[int] = None,
    sweep: Optional[int] = None,
    details: bool = True,
) -> dict[str, Any]:
    """Replay at logical ticks. No ticking loop, even for sparse traces."""
    if (
        not isinstance(trace, dict)
        or set(trace) != {"until", "sweep", "events"}
        or not isinstance(trace["events"], list)
    ):
        raise ValueError("need until, sweep and events")
    if visibility not in ("strict", "deferred") or refresh not in (
        "item",
        "namespace",
        "fixed",
    ):
        raise ValueError("invalid simulation mode")
    until = _time(trace["until"])
    period = _time(trace["sweep"], True)
    if sweep is not None:
        period = _time(sweep, True)
    if max_age is not None:
        _time(max_age, True)
    live: dict[Key, Entry] = {}
    counters = {
        key: 0
        for key in "reads hits misses stale_hits extensions unintended_extensions revivals extra_batches evictions resident_byte_ticks expired_byte_ticks".split()
    }
    observations = []
    partitions = []
    last = 0

    def touch(key: Key, t: int) -> Optional[Entry]:
        item = live.get(key)
        if item and item.close(t, period, counters):
            del live[key]
            return None
        return item

    for index, event in enumerate(trace["events"]):
        if not isinstance(event, dict):
            raise ValueError("expected event objects")
        at = _time(event.get("at"))
        if not last <= at <= until:
            raise ValueError("events out of order or outside horizon")
        last = at
        op = event.get("op")
        if op in ("put", "drop"):
            expected = {"op", "at", "scope", "key"}
            if op == "put":
                expected.update(("bytes", "ttl"))
            if set(event) != expected:
                raise ValueError("bad write or drop")
            key = _key(event)
            touch(key, at)
            if op == "drop":
                live.pop(key, None)
            else:
                ttl = _time(event["ttl"], True)
                size = _time(event["bytes"])
                live[key] = Entry(at, at, ttl, at + min(ttl, max_age or ttl), size)
        elif op == "get" and set(event) == {"at", "op", "items"}:
            items = event["items"]
            chunks = split_batch(items)
            if len(chunks) > 1:
                counters["extra_batches"] += 1
                if details:
                    partitions.append(dict(event=index, indices=chunks))
            by_scope = {r["scope"] for r in items if r["refresh"]}
            for r in items:
                key = _key(r)
                entry = touch(key, at)
                stale = entry is not None and at >= entry.end
                expired_age = (
                    entry is not None
                    and max_age is not None
                    and at >= entry.written + max_age
                )
                hit = (
                    entry is not None
                    and not expired_age
                    and (not stale or visibility == "deferred")
                )
                before = entry.end if entry else None
                effective = (refresh == "namespace" and key[0] in by_scope) or (
                    refresh == "item" and r["refresh"]
                )
                counters["reads"] += 1
                counters["hits" if hit else "misses"] += 1
                counters["stale_hits"] += int(hit and stale)
                if entry is not None and hit and effective:
                    nxt = at + entry.ttl
                    if max_age is not None:
                        nxt = min(nxt, entry.written + max_age)
                    if entry.end < nxt:
                        counters["extensions"] += 1
                        counters["unintended_extensions"] += int(not r["refresh"])
                        counters["revivals"] += int(stale)
                        entry.end = nxt
                if details:
                    observations.append(
                        dict(
                            event=index,
                            at=at,
                            scope=key[0],
                            key=key[1],
                            before=before,
                            after=entry.end if entry else None,
                            status="absent"
                            if entry is None
                            else "blocked"
                            if not hit
                            else "stale"
                            if stale
                            else "fresh",
                        )
                    )
        else:
            raise ValueError("unknown operation or extra fields")
    for key in list(live):
        touch(key, until)
    totals = dict(
        counters,
        resident_at_end=len(live),
        expired_at_end=sum(x.end <= until for x in live.values()),
    )
    return dict(
        visibility=visibility,
        refresh=refresh,
        max_age=max_age,
        sweep=period,
        metrics=totals,
        reads=observations,
        partitions=partitions,
    )


def compare(trace: dict[str, Any], max_age: Optional[int] = None) -> dict[str, Any]:
    """Separate the effects of batching, sweep delay, read renewals and a hard age cap."""
    strategies: dict[str, dict[str, Any]] = {
        "batched": dict(visibility="deferred", refresh="namespace"),
        "split": dict(visibility="deferred"),
        "strict": {},
        "fixed": dict(refresh="fixed"),
    }
    if max_age is not None:
        strategies["capped"] = dict(max_age=max_age)
    configs = {
        k: replay(trace, details=False, **v)["metrics"] for k, v in strategies.items()
    }
    changes = {}
    for b, a in (
        ("split", "batched"),
        ("strict", "split"),
        ("fixed", "strict"),
        ("capped", "strict"),
    ):
        if b not in configs:
            continue
        changes[f"{b}_minus_{a}"] = {k: y - configs[a][k] for k, y in configs[b].items()}
    return dict(policies=configs, delta=changes)


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("file")
    p.add_argument("--visibility", choices=["strict", "deferred"], default="strict")
    p.add_argument("--refresh", choices=["item", "namespace", "fixed"], default="item")
    p.add_argument("--max-age", type=int)
    p.add_argument("--sweep", type=int)
    p.add_argument("--compare", action="store_true")
    p.add_argument("--summary", action="store_true")
    a = p.parse_args(argv)
    try:
        trace = json.loads(Path(a.file).read_text(encoding="utf-8"))
        if a.compare:
            if a.visibility != "strict" or a.refresh != "item" or a.sweep is not None:
                p.error("comparison uses the trace sweep and fixed preset policies")
            output = compare(trace, a.max_age)
        else:
            output = replay(
                trace,
                visibility=a.visibility,
                refresh=a.refresh,
                max_age=a.max_age,
                sweep=a.sweep,
                details=not a.summary,
            )
        print(json.dumps(output, indent=2))
        return 0
    except (ValueError, OSError) as exc:
        p.error(str(exc))


def _entry() -> int:
    """Run the sample from source or from the installed wheel, independent of cwd."""
    import sys
    from pathlib import Path

    if sys.argv[1:] != ["--demo"]:
        if sys.argv[1:] in (["--help"], ["-h"]):
            print("Run the bundled example with decaydesk --demo.")
        return main()
    samples = Path(__file__).resolve().parent
    if (
        not (samples / "example.json").is_file()
        or not (samples / "pyproject.toml").is_file()
    ):
        from importlib.metadata import distribution

        dist = distribution("ls787-decaydesk")
        suffix = "share/ls787/decaydesk/example.json"
        match = next((f for f in dist.files or [] if f.as_posix().endswith(suffix)), None)
        if match is None:
            raise SystemExit(
                "Demo data unavailable. Install a wheel or use the source directory."
            )
        samples = Path(str(dist.locate_file(match))).parent
    return main([str(samples / "example.json"), "--summary"])


if __name__ == "__main__":
    raise SystemExit(_entry())
