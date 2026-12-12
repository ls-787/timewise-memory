# Memorypatch

Merge concurrent memory snapshots while preserving evidence sets and requiring decisions on coupled edits.

[中文入口](../README.zh-CN.md) · [Comparison and trade-offs](BENCHMARK.md) · [Compatibility](../CHANGELOG.md)

## Try it

Run the example from this directory with Python 3.9 or later. It uses only the standard library.

```sh
python memorypatch.py example.json
```

Selected output from the bundled example, using dotted paths and zero-based array indices.

```json
{
  "clean": true,
  "snapshot.facts.mira": {
    "desk": "C4",
    "evidence": [
      "badge",
      "chat",
      "log1"
    ],
    "language": "fr"
  }
}
```

Install only this tool in a virtual environment. The installed command includes the sample files. [Pinned installation](../INSTALL.md) is available for reproducible runs.

```sh
python -m pip install 'git+https://github.com/ls-787/timewise-memory.git#subdirectory=memorypatch'
memorypatch --demo
```

## Two agents update the same person

One changes Mira's desk and withdraws stale evidence. Another changes her language preference and adds a chat citation. With a common ancestor, the result retains both edits and keeps the old citation removed.

```python
from memorypatch import load, merge

plan = merge(load("example.json"))
assert plan["clean"]
assert plan["snapshot"]["facts"]["mira"] == {
    "desk": "C4",
    "language": "fr",
    "evidence": ["badge", "chat", "log1"],
}
```

### When two edits must stay together

```python
request = load("example-conflict.json")
plan = merge(request)
assert plan["snapshot"] is None
assert plan["conflicts"][0]["reason"] == "atomic"

choice = {"token": plan["token"], "choices": {"/facts/room/period": "right"}}
result = merge(request, choice)
assert result["snapshot"]["facts"]["room"]["period"] == {"start": 3, "stop": 6}
```

Each edit makes sense on its own. Taking the left start and right end would create the invalid interval [8, 6). Treating `/period` as one value requires an explicit choice.

## Prepare the snapshots

Supply `base`, `left` and `right` with identical `scope` strings. Each contains `facts`, a JSON object keyed by stable fact IDs. Values must be objects. Omit a key to express deletion. A field containing null is still present. Keep an immutable common ancestor and include the entire shared slice. A partial fetch can look like a deletion.

- Unchanged, identical and one-sided edits merge automatically. Object fields recurse under a shared ancestor. Independent additions of different objects under the same new ID require review.
- Use `atomic` for paths that must change as a unit, including coupled values or source-dependent evidence. Arrays are atomic by default.
- Use `sets` for unordered lists of independent string IDs. New entries from either side survive. A removed original entry stays removed even when the other branch adds a different entry. A whole-field deletion racing an edit is a conflict.
- Both policy lists use JSON pointers relative to each fact. Escape a slash as `~1` and a tilde as `~0`. Match object properties exactly. Do not address array elements or overlap rules. Explicitly set the policy required for your domain. There is no schema inference.

## A reviewable write path

```sh
python memorypatch.py example-conflict.json --redact
```

Exit 1 means unresolved conflicts. The report includes a hash of the normalized inputs and policy. For each conflict path choose `base`, `left` or `right` in a JSON file shaped like the Python example. Pass that file with `--resolve decisions.json`. Stale tokens, unknown paths, invalid snapshots and duplicate JSON keys exit 2. Partial decisions never yield a partial snapshot. `--redact` omits values and the merged document. Paths and IDs may still be sensitive.

Compare the live destination revision with the version you read before storing the result. Use transactional conditional writes and retry a merge with fresh data after a race. The token identifies the reviewed inputs. It does not lock a store. Validate business constraints after merging. Snapshots are processed in memory, with sorted object keys and repeated subtree comparisons up to 64 levels.

[Compare the merge against Git and LangGraph](BENCHMARK.md).

### Commit only against the reviewed version

Read the store revision alongside each input. After resolving a conflict, use a conditional write that requires the current revision to equal the reviewed one. If it changed, discard the pending decisions, read the new snapshot and merge again against the retained ancestor. The plan token binds input content. It cannot stop a separate writer racing your commit. Stores without conditional writes need serialization in the surrounding application.

## Background and tests

A Mem0 discussion on concurrent writes motivated explicit reconciliation of stale copies. [Read the source context](https://github.com/mem0ai/mem0/issues/3709).

```sh
python -m unittest -v test_memorypatch.py
```

[MIT](LICENSE) · [All tools in this collection](../README.md)
