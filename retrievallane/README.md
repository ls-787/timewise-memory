# Retrievallane

Compile scoped Qdrant filters and audit which memories disappear when a top-k limit runs too early.

[中文入口](../README.zh-CN.md) · [Comparison and trade-offs](BENCHMARK.md) · [Compatibility](../CHANGELOG.md)

## Try it

Run the example from this directory with Python 3.9 or later. It uses only the standard library.

```sh
python retrievallane.py example.json
```

Selected output from the bundled example, using dotted paths and zero-based array indices.

```json
{
  "exact": true,
  "top": [
    "work",
    "current"
  ],
  "post_filter": [
    "work"
  ],
  "missed_after_limit": [
    "current"
  ],
  "required_depth": 4
}
```

Install only this tool in a virtual environment. The installed command includes the sample files. [Pinned installation](../INSTALL.md) is available for reproducible runs.

```sh
python -m pip install 'git+https://github.com/ls-787/timewise-memory.git#subdirectory=retrievallane'
retrievallane --demo
```

## Diagnose the sample

```python
import json
from pathlib import Path
from retrievallane import audit, payload, qdrant_filter

sample = json.loads(Path("example.json").read_text())
report = audit(sample)
assert report["top"] == ["work", "current"]
assert report["post_filter"] == ["work"]
assert report["required_depth"] == 4
assert report["exact"] is True
point_payload = payload(sample["ranked"][1])
query_filter = qdrant_filter(sample["request"])
```

At tick 8 the first result has expired. The third grants access to Mira but explicitly excludes one of her teams. The fourth has just become visible. The service returned the right IDs, yet naïvely filtering the first two candidates would miss `current`.

## Integrate

1. Build each flat search payload with `payload(raw)` from a trusted source. Send this output as the Qdrant payload when indexing. Preserve the reserved version string, numeric end sentinel and marker in the deny array. Keep content and other fields outside this audit record. Rebuild older payloads when changing the schema.
2. Derive the request from trusted application state. Compile with `python retrievallane.py example-request.json --filter`. In Python, pass `models.Filter.model_validate(query_filter)` as the `query_filter` argument to `client.query_points` with the desired limit. [The executable comparison](benchmark.py) includes a full local integration.
3. Offline, supply a full unfiltered ranking of **raw metadata** for the same query, with deterministic ties, unique string IDs and a positive `k`. Supply `depth` to simulate a different prefetch cutoff (default k). Optional `returned` lists IDs actually observed. Restrict access to the audit data and reports since IDs alone may be sensitive.

| Fields | Semantics |
| --- | --- |
| tenant, project | Exact string match |
| agent, session | Exact or literal `*` on the record side only |
| live, since, until | Active and in [since, until). Use integer ticks from 0 to 2⁵³−2, null means unbounded |
| allow, deny | Arrays of `all`, `user:ID`, `team:ID`. At least one grant, no denial. Empty grants match nobody |
| user, teams, at | Single user, array of team IDs, request tick |

The audit counts every applicable reason, including overlaps. It reports the minimum global rank needed to obtain k visible records, or null if supply is insufficient. `hits` counts distinct overlapping IDs. `exact` also checks order. Both are null without observed results. The context hash normalizes team order and duplicates. It does not include query content, ranking or index revision.

Exit 1 indicates unexpected, hidden, duplicate or over-limit returned IDs. Add `--strict` to also fail on an order/coverage mismatch or losses at the simulated cutoff. The sample exits 1 in strict mode. The CLI separates `observed` from `simulated` and lists `exit_reasons`. Here the service matched the expected answer, while `simulated_cutoff_loss` flags a hypothetical ordering change. Existing top-level counters remain available. Input errors exit 2. Work is linear in records times team and audience sizes, plus sorting for canonicalization. Diagnostics use memory proportional to the ranked list.

This is an offline consistency check and query builder. Keep authorization and write validation in the application. A matching marker cannot authenticate metadata. Partial candidate lists and approximate retrieval change the meaning of the comparison. [See results and limitations](BENCHMARK.md).

## Background and tests

Qdrant combines native field conditions at search time. This project pairs a restricted compiler with an independent check over ranked IDs. [Read the source context](https://qdrant.tech/documentation/search/filtering/).

```sh
python -m unittest -v test_retrievallane.py
```

[MIT](LICENSE) · [All tools in this collection](../README.md)
