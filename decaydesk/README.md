# Decaydesk

Replay memory TTLs, split mixed-refresh batches and measure stale reads separately from delayed storage reclamation.

[中文入口](../README.zh-CN.md) · [Comparison and trade-offs](BENCHMARK.md) · [Compatibility](../CHANGELOG.md)

## Try it

Run the example from this directory with Python 3.9 or later. It uses only the standard library.

```sh
python decaydesk.py example.json --summary
```

Selected output from the bundled example, using dotted paths and zero-based array indices.

```json
{
  "metrics.reads": 10,
  "metrics.hits": 6,
  "metrics.expired_byte_ticks": 512
}
```

Install only this tool in a virtual environment. The installed command includes the sample files. [Pinned installation](../INSTALL.md) is available for reproducible runs.

```sh
python -m pip install 'git+https://github.com/ls-787/timewise-memory.git#subdirectory=decaydesk'
decaydesk --demo
```

## Start with a mixed batch

```python
from pathlib import Path
import json
from decaydesk import split_batch, replay, compare

trace = json.loads(Path("example.json").read_text())
indices = split_batch(trace["events"][2]["items"])
assert indices == [[0], [1]]
run = replay(trace, visibility="deferred", refresh="namespace")
assert run["metrics"]["unintended_extensions"] == 5
study = compare(trace, max_age=10)
assert study["policies"]["strict"]["stale_hits"] == 0
```

Two records share a namespace. One should expire after five ticks. The other is frequently refreshed. A backend that combines refresh flags across their namespace can extend the first one five times without a request.

```sh
python decaydesk.py example.json --compare --max-age 10
python decaydesk.py example.json --visibility deferred --refresh namespace
python decaydesk.py example.json --sweep 2 --summary
```

## Trace and policy

Use integer ticks consistently, e.g. minutes. Set a positive periodic `sweep`, an observation horizon `until` and an ordered `events` array. Ties follow input order. Malformed records, nonpositive durations and decreasing times exit 2. Each write starts a new lifetime. Other operations never insert missing keys.

| op | Fields besides at | Meaning |
| --- | --- | --- |
| put | scope, key, bytes, ttl | Insert or replace a nonnegative size with positive lifetime |
| drop | scope, key | Remove immediately if present |
| get | items | Read a batch of distinct (scope, key) pairs with explicit boolean refresh |

Strict visibility blocks reads at the deadline. Deferred visibility returns a record until its physical sweep, allowing revival. Sweeps run at positive multiples of the period before events and delete deadlines **strictly earlier** than the sweep tick. An optional age cap limits deadlines from the last write and blocks reads at that cap even in deferred mode. This is an application policy.

Per-item refresh uses the requested flag. Namespace mode applies any positive flag to the entire scope in this batch, including when the requesting key is missing. Fixed mode never renews. Mixed scopes can be partitioned into the minimum one or two calls by grouping within each scope, then combining groups across scopes. Use the zero-based indices to restore result order. Splitting is appropriate only for independent reads. It changes transaction boundaries and can cost a round trip.

## Interpret the report

`reads` gives states before and deadlines after each decision. `partitions` shows proposed splits for mixed batches. `extra_batches` is potential cost, independent of the selected mode. `revivals` counts expired hits that extend the deadline. A byte held for one tick contributes one resident byte-tick. An expired record can still contribute until swept or overwritten. The integral ends at `until`. Compare mode shows presets and pairwise signed deltas.

The implementation accounts for each lifetime at its next touch, skipping idle ticks. Expected time is linear in operations plus individual reads. Summary mode maintains state for distinct touched keys and the current batch. Detailed mode also stores read history. [See measured adapter behavior](BENCHMARK.md).

## Background and tests

A LangGraph SQLite report about mixed refresh flags suggested a test for the interaction of read batches and delayed sweeps. [Read the source context](https://github.com/langchain-ai/langgraph/issues/8806).

```sh
python -m unittest -v test_decaydesk.py
```

[MIT](LICENSE) · [All tools in this collection](../README.md)
