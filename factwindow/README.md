# Factwindow

Replay what an agent knew about a past or future fact with an append-only SQLite ledger and interval timelines.

[中文入口](../README.zh-CN.md) · [Comparison and trade-offs](BENCHMARK.md) · [Compatibility](../CHANGELOG.md)

## Try it

Run the example from this directory with Python 3.9 or later. It uses only the standard library.

```sh
python factwindow.py replay example.json
```

Selected output from the bundled example, using dotted paths and zero-based array indices.

```json
{
  "0.status": "consistent",
  "1.status": "conflict",
  "1.claims.0.event": "badge-2"
}
```

Install only this tool in a virtual environment. The installed command includes the sample files. [Pinned installation](../INSTALL.md) is available for reproducible runs.

```sh
python -m pip install 'git+https://github.com/ls-787/timewise-memory.git#subdirectory=factwindow'
factwindow --demo
```

## A correction that arrived four days late

Mira's badge log and a reservation agree on desk B7 for May 5. On May 9 a corrected badge record says C4 during May 2–6. Replaying May 5 with knowledge through May 6 gives agreement. Advancing only the knowledge cutoff exposes a conflict.

```python
import json
from factwindow import Ledger, query

with open("example.json", encoding="utf-8") as f:
    case = json.load(f)
with Ledger() as ledger:
    assert ledger.append(case["events"])["added"] == 3
    early, late, timeline = [query(ledger, q) for q in case["queries"]]

assert (early["status"], late["status"]) == ("consistent", "conflict")
assert [s["status"] for s in timeline] == [
    "absent",
    "consistent",
    "conflict",
    "consistent",
    "absent",
]
```

## Keep a local history

```sh
python factwindow.py append desk.sqlite example-events.jsonl
python factwindow.py query desk.sqlite example-at.json
```

`append` writes a JSONL file in one SQLite transaction. A retry with the same normalized events is safe. Different content under a reused event ID or simultaneous revisions of one claim roll back the whole batch. Use one connection per worker. The CLI query opens an existing database in read-only mode. An absent fact or conflict is a valid result. Invalid input and database failures exit 2.

### Record an assertion or withdrawal

| Field | Contract |
| --- | --- |
| scope, subject, relation | Required strings identifying a single-valued property in an exact namespace. |
| claim | Stable identity of one account of that property. Different sources can disagree. |
| event | Unique string per scope and revision. |
| known | First time this revision became available to the answering system. |
| op | `assert` replaces the entire prior revision of this claim. `withdraw` removes it from the new knowledge snapshot. |
| since, until | Effective interval of an assertion. Start inclusive, optional end exclusive. |
| value, source | An assertion requires a finite JSON value. Either operation can cite an optional source ID. |

Use timestamps with seconds and a known offset, such as `2026-05-06T17:00:00+08:00`. Precision is at most six decimal places. UTC normalization happens before comparisons. Out-of-order import is supported. Backdating `known` changes historical answers, so retain the original observation time. A real-world move should usually close the old interval and create a second claim for the new one. A correction rewrites one claim's account of history at a later knowledge time.

### Inspect the evidence

Use `Ledger.at(Key(scope, subject, relation), effective=..., known=..., explain=True)` or supply the key fields and times as JSON. For a timeline replace `effective` with `start` and `stop`. At the cutoff the latest available revision wins **within each claim**. The second filter checks effective time. Independent claims with different canonical JSON values are retained as a conflict. Agreement preserves all source references. A missing claim and a claim whose value is null produce different results.

## Graphiti edge snapshots

`append ledger.sqlite edges.jsonl --edges` accepts one serialized, dated EntityEdge per line. It maps group, source node, name, edge UUID and target node to scope, subject, relation, claim and value. Creation and expiry control record visibility. Validity and invalidity control effective time. Unknown starts and empty record windows are rejected. Capture revisions as they happen if previous versions matter. Reimporting a changed snapshot with a reused event ID will fail.

SQLite keeps the payload locally without built-in encryption. Scope is a lookup dimension. Enforce permissions before giving anyone database access. A withdrawal preserves history. Use another storage policy where physical deletion is required. Point reads scan known revisions for one indexed key. Timelines sort boundaries and emit active evidence per segment, which can be quadratic for many overlaps.

[Compare with DuckDB over 4,860 historical lookups](BENCHMARK.md).

## Background and tests

A Graphiti discussion of future invalidation and record expiry illustrates why two time axes matter. [Read the source context](https://github.com/getzep/graphiti/issues/2012).

```sh
python -m unittest -v test_factwindow.py
```

[MIT](LICENSE) · [All tools in this collection](../README.md)
