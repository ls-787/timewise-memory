# Forgetplan

Trace a forgotten episode through facts, summaries and caches, then check the revisions used for reconstruction.

[中文入口](../README.zh-CN.md) · [Comparison and trade-offs](BENCHMARK.md) · [Compatibility](../CHANGELOG.md)

## Try it

Run the example from this directory with Python 3.9 or later. It uses only the standard library.

```sh
python forgetplan.py example.json --why profile-vector
```

Selected output from the bundled example, using dotted paths and zero-based array indices.

```json
{
  "path": [
    "chat-1",
    "desk",
    "profile",
    "profile-vector"
  ]
}
```

Install only this tool in a virtual environment. The installed command includes the sample files. [Pinned installation](../INSTALL.md) is available for reproducible runs.

```sh
python -m pip install 'git+https://github.com/ls-787/timewise-memory.git#subdirectory=forgetplan'
forgetplan --demo
```

## One request, several stores

```python
from forgetplan import read, plan, explain, verify

graph = read("example.json")
report = plan(graph)
assert report["summary"] == {
    "nodes": 7,
    "unaffected": 1,
    "quarantine": 6,
    "remove": 3,
    "rebuild": 3,
}
assert explain(report, "profile-vector") == ["chat-1", "desk", "profile", "profile-vector"]
assert verify(graph, read("example-receipts.json"))["consistent"]
```

The first chat is the only source of a private note. A second chat independently supports the desk assignment. The note and a cached answer lose their basis. The desk, summary and vector can be regenerated in that order. This command reads local JSON and emits a plan. It has no database credentials or deletion commands.

## Declare provenance

Use one complete scope per file. Each node has a unique string `id`, `store` and current revision `rev`. Original sources omit `recipes`. The `forget` list can contain one or more source IDs. A derived node must declare every input that may have influenced its stored material.

```json
{"id":"summary","store":"notes","rev":"17","recipes":[["chat","profile"],["verified-note"]]}
```

Each inner list requires **all** of its members. Any one complete list suffices to regenerate the object. Here the summary can come from the chat plus the profile, or from a verified note alone. An independent recipe must actually be adequate for your application. A branch that merely cites the same original source is still dependent on it.

## Read and verify the plan

1. Run `forgetplan example.json`. Quarantine the entire affected set in your application before considering any surviving result. `--why ID` gives one shortest influence chain.
2. Treat `remove` items as a set of unsupported or explicitly targeted objects. The planner makes no assumption about physical deletion order or database constraints. The remaining `rebuild` items are ordered by input availability. Every rebuild requires replacing the old material and obsolete references.
3. Record one result per action and the original plan token. Removals carry `id`, `action` and `old`. Rebuilds also carry a different nonempty `new` version and an `inputs` map from required parent IDs to their exact revisions. The [sample receipts](example-receipts.json) illustrate the format.
4. Run `forgetplan example.json --verify example-receipts.json`. Exit 1 reports incomplete or inconsistent work. Malformed input, unknown parents, stale review tokens, duplicate or out-of-plan results exit 2. Order of receipts is immaterial. The file reader rejects duplicate keys at every nesting level, even when the two values agree. In Python, use `read(path)` before calling `verify`. Once a normal decoder has discarded duplicate keys they cannot be recovered.

In the example, `private-note` has no remaining source, `desk` can be rebuilt from `chat-2`, and `profile-vector` must wait until the new profile revision is confirmed. Removing the desk receipt leaves its downstream results unverified even if they claim to have used a new version. Obtain independent deletion or version-readback evidence from the backing store before closing the request.

The planner follows potential influence through every declared recipe. It then derives remaining support from surviving sources. A cycle cannot support itself without independent inputs. Unfounded cycles already present in the original export fail validation. Graph walks take linear work in nodes and input references after deterministic sorting. The graph and plan live in memory.

Receipts are assertions from your own workers. This tool checks their internal consistency only. It cannot inspect backups, undeclared replicas, access restrictions or the contents of new versions. Keep IDs and lineage private. [Compare with Graphiti and NetworkX](BENCHMARK.md).

## Background and tests

A Graphiti issue on shared facts and derived summaries motivated an offline cross-store review. [Read the source context](https://github.com/getzep/graphiti/issues/2034).

```sh
python -m unittest -v test_forgetplan.py
```

[MIT](LICENSE) · [All tools in this collection](../README.md)
