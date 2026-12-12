# Does applying scope before a limit change the answer?

The [Qdrant filter language](https://qdrant.tech/documentation/search/filtering/) supports positive and negative clauses, matching an element of an array and numeric ranges. The [Python client's local implementation](https://github.com/qdrant/qdrant-client) lets us exercise actual filters and rankings without running a service. This comparison uses qdrant-client 1.20.1 on Python 3.13.

```sh
python -m venv .bench
. .bench/bin/activate
python -m pip install -r requirements-bench.txt
python benchmark.py --verify
```

## Design

Generate 1,152 flat payloads using seed 719. Vary project, tenant, agent, session, active state, validity interval, user and team grants and denials. Use two integer vector dimensions and dot products chosen to avoid ties in float32. For 72 requests with varying identity and time, compare **all ordered IDs** from a Qdrant filtered query with a separate rule evaluator over the unfiltered ranking. Then truncate the unfiltered ranking at three depths before applying the same evaluator. This is an application-ordering control. Qdrant itself can apply the constraints during search.

| Method | Requested top-five positions recovered out of 360 |
| --- | ---: |
| Qdrant with the compiled filter | 360 |
| Post-filter 5 | 19 |
| Post-filter 25 | 105 |
| Post-filter 100 | 323 |

All 5,206 visible memberships agreed in order. A global depth of 215 was needed to fill every request with post-filtering on this workload. This number depends on the population. It is unsafe as a general setting.

## Missing fields

Repeat a matching record with each of ten filter fields removed individually. With only the negative deny check, the copy missing its deny array also matches. Requiring the reserved array member in a positive clause removes this extra match. The compiled filter excluded all ten incomplete copies. Arbitrary corruption, forged values and partial array edits are outside this check.

Choose Qdrant directly for flexible native filters and vector search. Use this compiler and offline evaluator together when a single declared scope must stay consistent with an independent ordering check. No claim about approximate search, distributed indexes, access control, latency or production error rates. See [measured results](results.json).

中文摘要。72 个查询在 Qdrant 本地模式与独立审计下的可见结果和次序一致。额外测试覆盖字段缺失。预取深度只适用于这个合成样本，真实部署应按自身数据验算。
