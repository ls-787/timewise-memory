# Which collisions need a decision?

Take two copies of the same profile, change each independently and reconcile them. Predeclare a merge policy for seven edit patterns, each repeated on 24 profile variants. These 168 synthetic histories exercise distinct rules. Their frequencies are fixed by design.

| Edit pattern | Cases | Git one line | Git indent 2 | Recursive fields | Declared policy | Stale whole writes losing a mergeable edit |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| One side only | 24 | 0 | 0 | 0 | 0 | 24 |
| Identical edit | 24 | 0 | 0 | 0 | 0 | 0 |
| Different fields | 24 | 24 | 0 | 0 | 0 | 24 |
| Add independent source IDs | 24 | 24 | 24 | 24 | 0 | 24 |
| Same field, different values | 24 | 24 | 24 | 24 | 24 | — |
| Delete versus update | 24 | 24 | 24 | 24 | 24 | — |
| Two changes to a coupled time interval | 24 | 24 | 24 | 0 | 24 | — |
| Total | 168 | 120 | 96 | 72 | 72 | 72 / 96 |

## Why the two columns with 72 conflicts disagree

**Recursive fields** descend into maps and treat lists as whole values. Two readers appending evidence create a conflict under this rule. Independent changes to start and stop pass cleanly, producing 24 intervals starting at 8 and ending at 6. The field control is an independent implementation for this fixed schema.

**Declared policy** combines evidence memberships and keeps interval endpoints together. It releases all 96 policy-mergeable documents exactly as specified, withholds the other 72 and checks the result of resolving each by choosing the right side. It needs an explicit declaration from the caller. With a list whose order is meaningful, a set rule could lose information.

**Text conflicts** are nonzero conflict statuses from [git merge-file --diff3](https://git-scm.com/docs/git-merge-file). The same inputs are sorted by key in both serializations. Just changing line breaks removes 24 conflicts for disjoint edits. A deleted object becomes an empty file. Every unconflicted output is decoded and checked. Git offers history, branches and text conflict tooling. The count depends on serialization and cannot be treated as a rate of wrong decisions.

**Whole writes** simulate two readers of one [LangGraph InMemoryStore](https://docs.langchain.com/oss/python/langgraph/memory) key, first persisting the left snapshot then the stale right one even when unchanged. The last column counts policy-mergeable cases whose final value differs from the target document. The control tests a stale client, outside the store's key replacement contract. [All results](results.json).

## Reproduce

```sh
git --version
python -m venv .bench
. .bench/bin/activate
python -m pip install -r requirements-bench.txt
python benchmark.py --verify
python -O benchmark.py --verify
```

Tested with Git 2.50.1, Python 3.13 and pinned LangGraph packages. Git operates on temporary files. The store runs in memory. Throughput and concurrent transactions are outside the experiment.

中文摘要。相同样本仅调整换行便少了 24 个文本冲突。逐字段与声明策略各有 72 个冲突，但前者把新增证据送审，同时放行 24 个无效区间。应按字段语义逐类比较。
