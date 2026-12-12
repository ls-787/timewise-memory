"""Replay mixed refresh decisions in two in-memory LangGraph SQLite stores."""

import argparse
import json
import random
from datetime import datetime, timedelta
from pathlib import Path

from cachetools import TTLCache
from langgraph.store.base import GetOp
from langgraph.store.sqlite import SqliteStore

from decaydesk import compare, replay, split_batch


def trace():
    rng = random.Random(199)
    keys = [dict(scope="notes" + str(i % 3), key=f"k{i}") for i in range(54)]
    events = [
        dict(op="put", at=0, ttl=13, bytes=100 + 3 * i, **k) for i, k in enumerate(keys)
    ]
    for t in range(1, 121):
        sample = [*keys[:3], *rng.sample(keys[3:], 10)]
        events.append(
            dict(
                op="get",
                at=t,
                items=[
                    dict(**k, refresh=(i == 1 or (i >= 3 and rng.random() < 0.41)))
                    for i, k in enumerate(sample)
                ],
            )
        )
    return dict(until=120, events=events, sweep=9)


def sql(data, split):
    mismatches = 0
    origin = datetime(2026, 1, 1)

    def stamp(n):
        return (origin + timedelta(minutes=n)).isoformat(sep=" ")

    def readtime(s):
        return (datetime.fromisoformat(s) - origin) // timedelta(minutes=1)

    ref = replay(data, visibility="deferred", refresh="item" if split else "namespace")
    obs = iter(ref["reads"])
    checked = deleted = 0
    with SqliteStore.from_conn_string(":memory:", ttl={"refresh_on_read": True}) as store:
        store.setup()
        conn = store.conn
        clock = [0]
        conn.create_function("current_timestamp", 0, lambda: stamp(clock[0]))
        for ev in data["events"]:
            t = ev["at"]
            clock[0] = t
            if ev["op"] == "put":
                store.put((ev["scope"],), ev["key"], {"active": True}, ttl=ev["ttl"])
                # Freeze just the initial wall-clock deadlines. Reads and sweeps use real backend logic.
                conn.execute(
                    "UPDATE store SET expires_at=? WHERE key=?",
                    (stamp(ev["ttl"]), ev["key"]),
                )
                continue
            if t % data["sweep"] == 0:
                deleted += store.sweep_ttl()
            req = ev["items"]
            bins = split_batch(req) if split else [list(range(len(req)))]
            got = {}
            for indices in bins:
                ops = [
                    GetOp((req[i]["scope"],), req[i]["key"], refresh_ttl=req[i]["refresh"])
                    for i in indices
                ]
                got.update(dict(zip(indices, store.batch(ops), strict=True)))
            deadlines = dict(conn.execute("SELECT key,expires_at FROM store"))
            for i, r in enumerate(req):
                expected = next(obs)
                mismatches += int(not expected["key"] == r["key"])
                mismatches += int(
                    not (got[i] is not None) == (expected["status"] in ("stale", "fresh"))
                )
                mismatches += int(
                    not expected["after"]
                    == (readtime(deadlines[r["key"]]) if r["key"] in deadlines else None)
                )
                checked += 1
    if not (checked == len(ref["reads"]) and deleted == ref["metrics"]["evictions"]):
        raise AssertionError(
            "Reference check failed for checked == len(ref['reads']) and deleted == ref['metrics']['evictions']"
        )
    return dict(reads_and_deadlines=checked, swept=deleted, mismatches=mismatches)


def run():
    d = trace()
    timer = [0]
    cache = TTLCache(maxsize=80, ttl=13, timer=lambda: timer[0])
    fixed = replay(d, refresh="fixed")
    pos = 0
    for event in d["events"]:
        timer[0] = event["at"]
        if event["op"] == "put":
            cache[event["key"]] = True
        else:
            for r in event["items"]:
                if not (
                    bool(cache.get(r["key"])) == (fixed["reads"][pos]["status"] == "fresh")
                ):
                    raise AssertionError(
                        "Reference check failed for bool(cache.get(r['key'])) == (fixed['reads'][pos]['status'] == 'fresh')"
                    )
                pos += 1
    return dict(
        seed=199,
        sqlite_batched=sql(d, False),
        sqlite_split=sql(d, True),
        fixed_ttl_checks=pos,
        policies=compare(d, 30)["policies"],
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    result = run()
    if (
        args.verify
        and json.loads(Path(__file__).with_name("results.json").read_text()) != result
    ):
        raise SystemExit("reference results changed")
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
