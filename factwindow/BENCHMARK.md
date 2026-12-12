# Does the old claim come back after a correction?

Use a fixed knowledge cutoff and ask what was true at a different effective time. If validity filtering happens before revision selection, a superseded version may appear again whenever its corrected interval ends.

## Experiment

Seed 66 builds 216 [Graphiti EntityEdge](https://github.com/getzep/graphiti/blob/d34b01a4c3931ee320ced9ac72756075f970d3d1/graphiti_core/edges.py) objects across two scopes and nine subjects, using graphiti-core 0.32.1. We serialize through the actual model, convert the two timestamp intervals, add explicit correction events, shuffle and append the 317 events. An identical reverse-order replay must insert zero records.

An independent [DuckDB](https://duckdb.org/docs/stable/sql/functions/window_functions) query stores the events as typed timestamps, joins each question to all revisions recorded by its cutoff and uses ROW_NUMBER to select the latest revision of each claim. It filters withdrawals and effective intervals in an outer query. A second, deliberately flawed SQL plan applies effective-time filtering before ranking. Both plans use the same input events.

| Observation | Result |
| --- | ---: |
| Point queries across scopes, people and both time axes | 4,860 |
| Complete timelines checked at those points | 180 |
| Empty / consistent / conflicting answers | 1,959 / 1,563 / 1,338 |
| Set differences against correctly ordered SQL | 0 |
| Differences with validity filtering moved before ranking | 2,068 |

The comparison checks the exact event ID sets, including conflicts, and compares each timeline's covering segment to the corresponding point query. This negative control demonstrates a query-order failure. It does not attribute that failure to Graphiti or DuckDB. [Results](results.json).

## Run

```sh
python -m venv .bench
. .bench/bin/activate
python -m pip install -r requirements-bench.txt
python benchmark.py --verify
python -O benchmark.py --verify
python integration.py
python -O integration.py
```

The benchmark counts mismatched query positions, point disagreements, segment differences and coverage errors while it runs. Multiple discrepancies at one query contribute once to the union. A second import is performed unconditionally. Verification rejects nonzero discrepancies and unexpected inserts before checking the saved metrics. The fault-injection suite adds an impossible event to both SQL answers at one query, preserving the control-to-control difference count. A second test replaces 180 point answers and checks that the measured count is 180. Both tests exercise verification even under Python optimization.

Tested on Python 3.13. No graph server or model is started. This is synthetic history constructed to include shortened claims and withdrawals. The error counts cannot estimate a production incident rate. The SQL comparison starts after conversion. Edge timestamp semantics are separately exercised in unit tests.

Use Graphiti for ingestion, entity resolution and graph search. Use an analytical database for large historical joins. Factwindow suits local forensic exports where the revision that produced an answer matters. A present-day export cannot restore overwritten versions.

## 中文摘要

用真实 Graphiti 数据结构构造 216 条关系，经导入、更正和撤回形成 317 条事件。4,860 次时点查询及其时间线片段都与独立 DuckDB 查询吻合。负对照先筛有效期再选修订，2,068 次出现差异。这是人为构造的查询顺序错误。
