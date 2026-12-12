"""Compare point and range history against DuckDB on actual Graphiti edge objects."""

import os

os.environ.setdefault("GRAPHITI_TELEMETRY_ENABLED", "false")
import argparse
import json
import random
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import duckdb
from graphiti_core.edges import EntityEdge

from factwindow import Key, Ledger, edge_events


def stamp(i):
    return (datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(days=i)).isoformat()


def facts(rng):
    items = []
    for i in range(216):
        start = rng.randrange(18)
        known = start + rng.randrange(-5, 6)
        edge = EntityEdge(
            uuid=f"c{i}",
            group_id=f"g{i % 2}",
            source_node_uuid=f"user{i % 9}",
            target_node_uuid=f"v{rng.randrange(4)}",
            name="desk",
            fact=f"synthetic claim {i}",
            valid_at=stamp(start),
            created_at=stamp(known),
            invalid_at=stamp(start + rng.randint(1, 9)) if i % 3 else None,
            expired_at=stamp(known + rng.randint(2, 8)) if i % 5 == 0 else None,
        )
        data = edge.model_dump(mode="json")
        items.extend(edge_events(data))
        if i % 3 == 0 and i % 5 != 0:
            items.append(
                dict(
                    scope=edge.group_id,
                    subject=edge.source_node_uuid,
                    relation=edge.name,
                    claim=edge.uuid,
                    event=edge.uuid + "/fix",
                    op="assert",
                    known=stamp(known + 2),
                    since=stamp(start + 1),
                    until=stamp(start + 3),
                    value="corrected",
                )
            )
    rng.shuffle(items)
    return items


def control(db, prefilter):
    # The first query ranks all known revisions. The negative control changes the order.
    valid = "operation = 'assert' AND since <= effective AND (until_at IS NULL OR effective < until_at)"
    sql = f"""
       WITH ranked AS (
           SELECT q.qid, q.effective, f.*,
              ROW_NUMBER() OVER(PARTITION BY q.qid, f.claim ORDER BY f.recorded DESC) AS revision
           FROM questions q JOIN facts f ON q.actor=f.actor AND q.tenant=f.tenant
           WHERE f.recorded <= q.cutoff {"AND " + valid if prefilter else ""}
       )
       SELECT qid,event FROM ranked WHERE revision=1 AND {valid}
    """
    output = defaultdict(set)
    for q, e in db.execute(sql).fetchall():
        output[q].add(e)
    return output


def run():
    items = facts(random.Random(66))
    db = duckdb.connect(":memory:")
    db.execute(
        "CREATE TABLE facts(tenant VARCHAR,actor VARCHAR,claim VARCHAR,event VARCHAR,operation VARCHAR,recorded TIMESTAMPTZ,since TIMESTAMPTZ,until_at TIMESTAMPTZ)"
    )
    db.executemany(
        "INSERT INTO facts VALUES (?,?,?,?,?,?,?,?)",
        [
            [
                e.get(k)
                for k in (
                    "scope",
                    "subject",
                    "claim",
                    "event",
                    "op",
                    "known",
                    "since",
                    "until",
                )
            ]
            for e in items
        ],
    )
    queries = [
        (f"g{g}", f"user{u}", stamp(t), stamp(c))
        for g in range(2)
        for u in range(9)
        for c in range(0, 30, 3)
        for t in range(27)
    ]
    db.execute(
        "CREATE TABLE questions(qid INTEGER, tenant VARCHAR, actor VARCHAR, effective TIMESTAMPTZ, cutoff TIMESTAMPTZ)"
    )
    db.executemany(
        "INSERT INTO questions VALUES (?,?,?,?,?)", [(i, *q) for i, q in enumerate(queries)]
    )
    gold = control(db, False)
    wrong = control(db, True)
    db.close()
    statuses = Counter()
    ranges = {}
    with Ledger() as ledger:
        changes = ledger.append(items)
        replay = ledger.append(reversed(items))
        point_mismatch = segment_mismatch = missing_segment = any_mismatch = 0
        for i, (tenant, actor, t, c) in enumerate(queries):
            key = Key(tenant, actor, "desk")
            result = ledger.at(key, effective=t, known=c)
            statuses[result["status"]] += 1
            if (key, c) not in ranges:
                ranges[key, c] = ledger.timeline(
                    key, start=stamp(0), stop=stamp(27), known=c
                )
            spans = [
                s
                for s in ranges[key, c]
                if datetime.fromisoformat(s["start"])
                <= datetime.fromisoformat(t)
                < datetime.fromisoformat(s["stop"])
            ]
            wrong_point = {r["event"] for r in result["claims"]} != gold[i]
            uncovered = len(spans) != 1
            wrong_segment = uncovered or result["claims"] != spans[0]["claims"]
            point_mismatch += int(wrong_point)
            missing_segment += int(uncovered)
            segment_mismatch += int(wrong_segment)
            any_mismatch += int(wrong_point or wrong_segment)
    return dict(
        seed=66,
        original_edges=216,
        events=changes["added"],
        point_queries=len(queries),
        timelines=len(ranges),
        statuses=dict(statuses),
        duplicate_imports=replay["duplicates"],
        unexpected_inserts=replay["added"],
        point_mismatch=point_mismatch,
        segment_mismatch=segment_mismatch,
        invalid_coverage=missing_segment,
        point_or_range_mismatch=any_mismatch,
        effective_first_mismatch=sum(gold[i] != wrong[i] for i in range(len(queries))),
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    result = run()
    if args.verify and (
        result["point_or_range_mismatch"]
        or result["unexpected_inserts"]
        or result["duplicate_imports"] != result["events"]
    ):
        raise SystemExit(
            "point, timeline or reimport mismatch: " + json.dumps(result, sort_keys=True)
        )
    if (
        args.verify
        and json.loads(Path(__file__).with_name("results.json").read_text()) != result
    ):
        raise SystemExit("reference results changed")
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
