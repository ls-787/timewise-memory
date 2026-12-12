# Entitybridge

Match memory identities across two catalogs and show the best alternative if any proposed link is forbidden.

[中文入口](../README.zh-CN.md) · [Comparison and trade-offs](BENCHMARK.md) · [Compatibility](../CHANGELOG.md)

## Try it

Run the example from this directory with Python 3.9 or later. It uses only the standard library.

```sh
python entitybridge.py example.json
```

Selected output from the bundled example, using dotted paths and zero-based array indices.

```json
{
  "gain": 61,
  "accepted": [
    [
      "essay",
      "paper"
    ],
    [
      "phone",
      "device"
    ]
  ],
  "review": [
    [
      "job-1",
      "task-a"
    ],
    [
      "job-2",
      "task-b"
    ]
  ]
}
```

Install only this tool in a virtual environment. The installed command includes the sample files. [Pinned installation](../INSTALL.md) is available for reproducible runs.

```sh
python -m pip install 'git+https://github.com/ls-787/timewise-memory.git#subdirectory=entitybridge'
entitybridge --demo
```

## Inspect the proposed merge

```python
from pathlib import Path
import json
from entitybridge import reconcile

data = json.loads(Path("example.json").read_text())
report = reconcile(data)
assert report["accepted"] == [["essay", "paper"], ["phone", "device"]]
assert report["alternatives"][0]["loss"] == 2
assert report["alternatives"][0]["add"] == [["job-1", "task-b"], ["job-2", "task-a"]]
```

Two similar job records could swap places for only two points of lost total gain. Both pairs go to review. A manually confirmed essay stays linked even below the score floor. The tool produces a plan and leaves both catalogs untouched.

## Build a plan

Use separate files for independent scopes. Each list of IDs (`left`, `right`) contains unique strings. An ID may appear on both sides. Supply `scores` as unique `[left, right, integer]` rows from your own retrieval or matching model. All numbers are nonnegative integers. The [benchmark](benchmark.py) includes a title-based example.

1. Declare human-confirmed `must` and forbidden `cannot` pairs as arrays of two IDs. Anchors must exist as candidates. Conflicts, duplicates and unknown IDs fail closed with exit 2.
2. Each remaining link earns `score - floor` if positive. Other links and abstention contribute zero and are left out. Anchors are fixed separately. The solver maximizes total gain with at most one match per ID. It uses sorted, deterministic rectangular assignments in connected components.
3. For each proposed free link, solve its component again with that link disabled. `loss` is the decrease in the global optimum. Apply `remove` and `add` to the proposal **for one witness at a time** to see the alternative. Zero indicates another optimum. Losses are score units, never probabilities.
4. Set `review` to the largest loss you will still inspect. The default of zero withholds ties. Only `accepted` includes approved links and robust proposals. Unresolved IDs include withheld pairs and unmatched records. Feed reviewed decisions back as anchors or exclusions and rerun.

Exit 0 for a valid plan, or 1 with `--strict` and a nonempty review queue. A missing true candidate can make the wrong link appear decisive. Many-to-one mappings and open-ended clustering need a different model.

## Cost

For component dimensions a ≤ b, the dense solver uses O(ab) working memory and O(a²b) work, repeated at most a+1 times. The default `--budget 50000000` limits the sum of these estimated work units. Exceeding it raises an error before allocating the oversized component. Block candidates by reliable metadata before increasing this bound. Witness output can itself be quadratic. [See the labeled comparison and a failure case](BENCHMARK.md).

## Background and tests

Entity resolution depends on candidate generation. A Graphiti issue on missed candidates motivates making the supplied graph and its limitations explicit. [Read the source context](https://github.com/getzep/graphiti/issues/1734).

```sh
python -m unittest -v test_entitybridge.py
```

[MIT](LICENSE) · [All tools in this collection](../README.md)
