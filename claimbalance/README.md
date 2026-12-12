# Claimbalance

Identify conflicting memory evidence, bound the signed vote over independent source sets and show which source removals change a decision.

[中文入口](../README.zh-CN.md) · [Comparison and trade-offs](BENCHMARK.md) · [Compatibility](../CHANGELOG.md)

## Try it

Run the example from this directory with Python 3.9 or later. It uses only the standard library.

```sh
python claimbalance.py example.json --without-each
```

Selected output from the bundled example, using dotted paths and zero-based array indices.

```json
{
  "naive_net": 1,
  "decision.minimum": -4,
  "decision.maximum": 2,
  "decision.status": "review",
  "sensitive": [
    "snapshot"
  ]
}
```

Install only this tool in a virtual environment. The installed command includes the sample files. [Pinned installation](../INSTALL.md) is available for reproducible runs.

```sh
python -m pip install 'git+https://github.com/ls-787/timewise-memory.git#subdirectory=claimbalance'
claimbalance --demo
```

## An answer that depends on which evidence you keep

```python
import json
from pathlib import Path
from claimbalance import analyze

case = json.loads(Path("example.json").read_text())
report = analyze(case, without_each=True)
choice = report["decision"]
assert (choice["minimum"], choice["maximum"]) == (-4, 2)
assert choice["status"] == "review"
assert report["sensitive"] == ["snapshot"]
```

Mira's log and a copy support the same desk. A conflicting interpretation used both the log and a snapshot. Counting every row gives a net of +1. Once a source can be used at most once, two equally weighted combinations give opposite directions. The report names one combination at each extreme.

## Make the policy explicit

Work on **one binary claim in one scope at one cutoff**. Resolve superseded records first. Each evidence row has a unique string `id`, `stance` of `for` or `against`, a positive integer `weight` and a nonempty list of distinct original `sources`. All listed sources are consumed together. Reuse a stable ID for copied or quoted material. A summary of a summary must point through to its underlying origins.

1. Give every original source capacity one. Find the largest total weight of any feasible collection. This objective can favor several weaker sources over one expensive interpretation. Weights are application assumptions.
2. Among **all combinations attaining that weight**, compute the smallest and largest signed totals, counting opposition negatively. Values between these bounds need not be attainable. `lower` and `upper` are concrete item IDs for the endpoints.
3. Mark `for` when the lower bound reaches the positive `threshold` (default 1). Mark `against` when the upper bound is at most its negative. Otherwise return `review`, including an empty evidence set.
4. With `--without-each`, remove each source and **all** claims depending on it, recompute the optimum and report changes in status. Without this test, sensitivity is null. `--strict` exits 1 on review or any detected sensitivity. Bad input and exhausted computation budgets exit 2.

The solver splits independent components and branches on the most contested origin. Set packing can require exponential time and memory. `--budget` limits pending and memoized search states, default 50,000. Large masks and leave-one-out witness lists still need RAM. Use the [independent reference formulation](benchmark.py) for other constraints.

Use this report to decide which underlying records to inspect. Source-disjoint sets can still share unrecorded influences. A directional outcome is conditional on the chosen weights and provenance and cannot verify truth. [CP-SAT and duplicate-source experiments](BENCHMARK.md).

## Background and tests

Multiple edges or summaries can restate a single episode. Keep the identity of the original sources when assessing corroboration. [Read the source context](https://github.com/getzep/graphiti/issues/1872).

```sh
python -m unittest -v test_claimbalance.py
```

[MIT](LICENSE) · [All tools in this collection](../README.md)
