# Writefold

Coalesce repeated memory writes, resume scoped embedding jobs and fan vectors back to distinct records without losing per-key metadata.

[中文入口](../README.zh-CN.md) · [Comparison and trade-offs](BENCHMARK.md) · [Compatibility](../CHANGELOG.md)

## Try it

Run the example from this directory with Python 3.9 or later. It uses only the standard library.

```sh
python writefold.py example.json
```

Selected output from the bundled example, using dotted paths and zero-based array indices.

```json
{
  "counts.puts": 3,
  "counts.jobs": 2,
  "counts.deletes": 1
}
```

Install only this tool in a virtual environment. The installed command includes the sample files. [Pinned installation](../INSTALL.md) is available for reproducible runs.

```sh
python -m pip install 'git+https://github.com/ls-787/timewise-memory.git#subdirectory=writefold'
writefold --demo
```

## One text, three records, two embedding jobs

```python
from pathlib import Path
import json
from writefold import Batch

window = Batch(json.loads(Path("example.json").read_text()))
assert window.plan()["counts"]["jobs"] == 2
receipts = window.collect(lambda scope, texts: [[1.0, 2.0] for text in texts])
rows = window.materialize(receipts)
assert rows[0]["value"]["source"] == "location"
assert rows[1]["value"]["source"] == "shipping"
assert rows[2]["value"] is None
assert len(window.waves(receipts)) == 3
```

Use a read-free, ordered write window where only the last state of each (scope, key) matters. Each record needs a stable event ID unique within the scope. Replayed identical events are ignored, including late retries after a delete. Reusing an event ID for a different operation is an error. A null value is a deletion. Other values are JSON objects with a nonempty `text` field. Each output retains the winning value and the unique event IDs seen for that key.

## Resume after worker interruption

```sh
python writefold.py example.json
python writefold.py example.json --receipts example-receipts.json
python writefold.py example.json --receipts example-receipts.json --output waves
```

- Make `model` identify a complete embedding configuration including preprocessing and model revision. The job key also incorporates dimension, scope and exact text. No cross-scope sharing, trimming or normalization. Group IDs must encode any isolation boundary you need.
- The plan lists pending requests. Limits apply to document count and total UTF-8 bytes of input strings per batch. Wire overhead and tokenizer limits are separate. One oversize final document fails the whole plan.
- In Python pass `collect(embed, receipts=previous, save=persist)`. The worker receives a scope and ordered list of texts and must return ordered vectors. The save callback accepts one token/job/vector receipt. Persist it durably in your application. Embedded vectors must be finite, nonzero and of the configured dimension. Successful earlier batches can be reused after a failure. Duplicate identical receipts are harmless.
- In CLI mode supply the saved list with `--receipts`. A receipt token binds the entire window and configuration. Wrong, conflicting or incomplete results fail with exit 2 when materializing. Partial results are valid for replanning. Enforce receipt provenance externally. The tool cannot detect an embedding service silently reordering valid vectors.
- Use `--output rows` for a store accepting precomputed vectors. Use `waves` if an index requires distinct texts per call. Each wave contains a single scope. The maximum multiplicity of a text determines the minimum number of waves for that scope, with at least one for deletes. [See the LangGraph adapter](benchmark.py).

Window folding changes intermediate states and timestamps. Avoid it for audit logs, increments, TTL renewals or dependent reads. The tool gives a plan, with no implicit atomicity across external writes. Treat plans and checkpoints as sensitive data. Sorting costs O(K log K) for K final keys, plus input serialization and copying of each destination vector. Plan enough memory for the window and generated rows. [Measured comparison](BENCHMARK.md).

## Background and tests

A reported mismatch between distinct texts and destination indices motivated testing the complete write and search cycle. [Read the source context](https://github.com/langchain-ai/langgraph/issues/8822).

```sh
python -m unittest -v test_writefold.py
```

[MIT](LICENSE) · [All tools in this collection](../README.md)
