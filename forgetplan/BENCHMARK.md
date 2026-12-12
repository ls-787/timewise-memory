# Shared facts and downstream copies

A seeded graph contains 444 objects. Eight are original episodes. One episode supports 96 directly linked facts, 64 of which have another source. We add 320 summaries, embeddings and index entries with alternative input sets, and 20 clean cache entries. All are synthetic.

## Direct edges

The benchmark calls [Graphiti's remove_episode](https://github.com/getzep/graphiti/blob/d34b01a4c3931ee320ced9ac72756075f970d3d1/graphiti_core/graphiti.py) from graphiti-core 0.32.1 on a single-scope in-memory fixture. All storage calls are mocks. The fixture has no mentioned entity nodes. This isolates the actual branching over shared edge support. No live graph or model is used.

| Direct edge outcome | Graphiti | Forgetplan |
| --- | ---: | ---: |
| Only the forgotten episode supports it | 32 deletions requested | 32 removals planned |
| Another episode supports it | 64 updates requested | 64 reconstructions planned |

The comparison checks membership by ID and confirms that the removed episode leaves the support lists. A reconstruction for a shared graph edge can consist of rewriting the list of sources. Graphiti also has entity-summary logic outside this control.

## Across stores

We use [NetworkX descendants](https://networkx.org/documentation/stable/reference/algorithms/generated/networkx.algorithms.dag.descendants.html) for the influence set. A separate topological pass on this acyclic workload evaluates the input alternatives of each object. The first-party implementation uses a queue of available inputs with a counter per recipe, which can also handle grounded cycles.

| Quantity | Count |
| --- | ---: |
| Quarantine, including the requested episode | 416 |
| Unaffected | 28 |
| No remaining reconstruction | 108 |
| Can be regenerated | 308 |
| Disagreements with either applicable control | 0 |

Deleting every reachable ID permanently would lose the 308 reconstructible objects. Leaving them untouched can retain the original information. Each selected recipe was checked for availability in the emitted order. [Results](results.json).

## Reproduce

```sh
python -m venv .bench
. .bench/bin/activate
python -m pip install -r requirements-bench.txt
python benchmark.py --verify
```

Tested on Python 3.13. Seed 411 sets the graph structure. This measures bookkeeping under declared lineage. It cannot verify hidden dependencies, content of regenerated summaries, physical deletion or transactions across stores. A production system needs its own inventory and storage checks.

## 中文摘要

用 444 个节点构造多存储依赖图。直接关系的去留与 Graphiti 实际方法一致，存储操作全部模拟。NetworkX 复核全部受影响节点，416 个需要先隔离，其中 108 个失去全部依据，另有 308 个可重建。回执核查只能证明所报版本和依赖一致。
