# Conflicts at the line, document and field level

Take two copies of the same profile, change each independently and reconcile them. We predeclare a merge oracle for seven edit patterns, replaying each on 24 small profile variants. These 168 synthetic histories are a regression matrix. They are not estimates of real update frequencies.

| Edit pattern | Cases | Git conflicts | Memorypatch conflicts | Stale whole writes losing a mergeable edit |
| --- | ---: | ---: | ---: | ---: |
| One side only | 24 | 0 | 0 | 24 |
| Identical edit | 24 | 0 | 0 | 0 |
| Different fields | 24 | 24 | 0 | 24 |
| Add independent source IDs | 24 | 24 | 0 | 24 |
| Same field, different values | 24 | 24 | 24 | — |
| Delete versus update | 24 | 24 | 24 | — |
| Both change an atomic validity interval | 24 | 24 | 24 | — |

**Git control.** Run [git merge-file --diff3](https://git-scm.com/docs/git-merge-file) on one compact sorted JSON line per profile. A deletion becomes an empty file. All unconflicted Git outputs match the oracle. Git correctly treats two edits on the same serialized line as competing. Another layout can change the number of conflicts. Git also supplies history, branches and text conflict tooling outside this project's scope.

**Store control.** Both workers read the same key from a real [LangGraph InMemoryStore](https://docs.langchain.com/oss/python/langgraph/memory). Write the left document and then the stale right document, even when the right copy was unchanged. This intentionally naive client loses an update on 72 of the 96 automatically mergeable cases. We omit this metric where the oracle itself requires a decision. InMemoryStore implements key replacement. Concurrency control remains an application choice. These are sequential writes from a simulated stale read.

**Structured result.** All 96 mergeable cases matched the full target document. In 72 conflicts the tool withheld the snapshot. Selecting the right side for each unresolved path then produced the expected document. In the interval scenario the two individually valid edits would jointly produce an end before the start, which is why the experiment declares this unit atomic. [Recorded data](results.json).

## Reproduce

```sh
git --version
python -m venv .bench
. .bench/bin/activate
python -m pip install -r requirements-bench.txt
python benchmark.py --verify
```

Tested with Git 2.50.1, Python 3.13 and the pinned LangGraph packages. Git operates on temporary files without an existing repository or user commits. The store runs in memory. No timing or transaction safety claim follows from this replay.

## 中文摘要

在七类并发写入中，工具按明确规则自动合并 96 个样例，另有 72 个保留冲突等待选择。Git 的单行文件比较多产生 48 个冲突。把两个旧快照整条先后写回 LangGraph 时，有 72 个可合并样例丢失部分更新。两种对照均取决于所选序列化和客户端行为。
