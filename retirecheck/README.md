# Retirecheck

Audit proposed graph memory retirements and preserve the remainder of temporary overrides.

[中文入口](../README.zh-CN.md) · [Comparison and trade-offs](BENCHMARK.md) · [Compatibility](../CHANGELOG.md)

## Try it

Run the example from this directory with Python 3.9 or later. It uses only the standard library.

```sh
python retirecheck.py example.json
```

Selected output from the bundled example, using dotted paths and zero-based array indices.

```json
{
  "ready": true,
  "decisions.0.action": "split",
  "decisions.0.continuation.valid_at": "2026-05-08T00:00:00.000000Z"
}
```

Install only this tool in a virtual environment. The installed command includes the sample files. [Pinned installation](../INSTALL.md) is available for reproducible runs.

```sh
python -m pip install 'git+https://github.com/ls-787/timewise-memory.git#subdirectory=retirecheck'
retirecheck --demo
```

## Keep the rest of the original interval

Mira uses B7 from May 1. She borrows C4 from May 5 until May 8. Sam also uses B7. The proposed change lists just Mira's original assignment. The expected output preserves Sam, closes Mira's first interval at May 5 and continues her B7 assignment from May 8.

```python
import json
from retirecheck import project, review

with open("example.json", encoding="utf-8") as f:
    proposal = json.load(f)

audit = review(proposal)
assert audit["ready"]
assert audit["decisions"][0]["action"] == "split"
snapshot = project(proposal, audit["token"])
assert len(snapshot["continuations"]) == 1

noisy = review(dict(proposal, proposed=["other"]))
assert noisy["unexpected"] == ["other"]
assert noisy["missing"] == ["old"]
```

## Build a review input

Provide a JSON object with four fields.

- `existing` is a **complete neighborhood** of serialized edges. Each edge needs `uuid`, `group_id`, `source_node_uuid`, `name` and `target_node_uuid` strings. Use timestamp strings with known UTC offsets for `valid_at` and optional `invalid_at` and `expired_at`. Effective intervals are half-open. Additional properties such as episode references are retained.
- `incoming` is one dated, unexpired edge with a new UUID. The subject, relation name and group must identify the exact area in which exclusivity applies. Include contextual qualifiers in that name or partition the export beforehand.
- `policy` maps relation names to `one` or `many`. With one value, a later conflicting start overrides its overlap. A previous interval resumes if the new one ends first. With many values, another target can coexist.
- `proposed` lists UUIDs nominated for retirement. Supply an empty array to discover missing cuts. Omitted edges outside the export cannot be detected.

## Inspect, then project

Use `retirecheck proposal.json` for a report. Exit 1 means a blocked proposal. Check `unexpected`, `missing`, `review` and the per-edge reasons. Equal or reversed precedence, undated boundaries, unknown multiplicity and overlapping expired records require review. Different scopes, subjects, relations, non-overlapping intervals and equal targets never justify retirement. This tool does not deduplicate same-target claims or audit every pre-existing conflict.

After reviewing a ready plan, use `retirecheck proposal.json --project TOKEN` with the emitted token. It binds the full input, including array order, policy and metadata. Any change requires another review. Invalid input or stale tokens exit 2. Supply `-` to read stdin.

Projection writes **only JSON to stdout**. Continuation IDs are deterministic and their parent and override IDs are included separately. This is a proposed effective-time view. For an actual database write, retain history, record fresh transaction timestamps and recheck the snapshot in a transaction. The token detects data changes and grants no permission to edit a database.

Review and projection are linear in the serialized neighborhood plus sorting diagnostic ID lists. The full request is held in memory. Use a fresh complete slice for each proposal. [Read the Graphiti comparison](BENCHMARK.md).

## Background and tests

A Graphiti report about candidate scope motivated an explicit review step before changing an exported neighborhood. [Read the source context](https://github.com/getzep/graphiti/issues/1728).

```sh
python -m unittest -v test_retirecheck.py
```

[MIT](LICENSE) · [All tools in this collection](../README.md)
