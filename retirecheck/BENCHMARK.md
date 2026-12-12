# A temporary assignment should have an end

The experiment starts with one desk assignment and a later one. The application gives **one** desk per person and assumes the previous assignment resumes after a temporary override, unless it has independently ended.

## Results

| Workload | Observation |
| --- | ---: |
| Seeded clean proposals | 360 |
| Older intervals requiring a cut | 315 |
| Disagreements on cut eligibility or date | 0 |
| Temporary overrides requiring a continuation | 109 |
| Projected day-by-day membership checks | 9,720 |
| Omitted cuts identified in a second pass | 315 |
| Injected unrelated subjects blocked | 360 |

The clean control calls [Graphiti's date resolution helper](https://github.com/getzep/graphiti/blob/d34b01a4c3931ee320ced9ac72756075f970d3d1/graphiti_core/utils/maintenance/edge_operations.py) through `graphiti-core==0.32.1`. Both inputs are real EntityEdge objects serialized before the helper mutates them. The benchmark compares eligibility and the new end of each older interval. It checks projected membership on 27 daily points per fixture against direct interval predicates, including the part of a prior assignment that should resume.

Two other passes test the review step. Removing the needed proposal must block all 315 eligible cases. Adding an unrelated subject must block every polluted list. Passing that unrelated candidate directly to `resolve_edge_contradictions` yields a cut in all 360 cases. That low-level helper receives candidates **already labeled contradictory**. We deliberately violate that input assumption. The experiment does not run graph retrieval or inference and does not establish that any Graphiti version proposes those candidates in production. [Full results](results.json).

## Reproduce

```sh
python -m venv .bench
. .bench/bin/activate
python -m pip install -r requirements-bench.txt
python benchmark.py --verify
```

Tested on Python 3.13 without a graph database or model calls. Seed 8 controls interval dates. Use Graphiti to extract and retrieve related entities. Use this check when the application knows which relations are exclusive and has a complete neighborhood export. If an assignment ends permanently on any replacement, the continuation rule here would be inappropriate.

## 中文摘要

用 Graphiti 的实际关系对象和时间处理函数核对 360 组干净输入。应缩短的 315 条关系及其截止日期一致。故意把其他主体送进候选列表时，工具在应用前阻断操作。109 条临时覆盖需要续接旧区间，投影后的有效关系按 9,720 个日期点验证。
