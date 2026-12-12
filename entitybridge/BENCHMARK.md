# Can a high score hide a fragile link?

Use real labels from the [pinned DBLP–ACM mirror](https://github.com/usc-isi-i2/rltk-experimentation/tree/34b6958f52f5d5c4e336e6da49ef38a323aaba5e/datasets/DBLP-ACM) and [NetworkX 3.7 maximum weight matching](https://networkx.org/documentation/stable/reference/algorithms/generated/networkx.algorithms.matching.max_weight_matching.html). Only the comparison requires network access to fetch the three CSV files. The tool contains no source records.

```sh
python3.13 -m venv .bench
. .bench/bin/activate
python -m pip install -r requirements-bench.txt
python benchmark.py /tmp/entitybridge-data --fetch --verify
```

Requires curl for the first fetch. Every input is checked by SHA-256. Omit `--fetch` to rerun from the local files.

## Title-only comparison

Normalize titles to lowercase ASCII alphanumeric tokens, join with spaces, apply RapidFuzz 3.14.7 ratio, round to integer and keep scores above 78. All 2,616 DBLP records compete for 2,294 ACM records. The 2,224 gold pairs have unique endpoints on both sides. The benchmark verifies that property. Use this algorithm only under a one-to-one assumption.

| Selection | Gold links recovered | False links | Gold links missed |
| --- | ---: | ---: | ---: |
| Direct candidates | 2,185 | 393 | 39 |
| All pairs implied by connected components | 2,185 | 396 | 39 |
| Maximum-gain proposal | 2,151 | 36 | 73 |
| Accept only exclusion losses above 4 | 2,090 | 1 | 134 |

The review queue contains 96 pairs, 61 of them correct. There are also unmatched records. The general NetworkX solver agrees on total gain **47,053**, and on the optimum after each of **2,187** individual edge exclusions over 2,105 candidate components. The component closure is a separate application control. NetworkX does not require that policy. Comparing objective values allows different choices among equally good solutions.

## Inspect the confident error

The one false automatic acceptance links reports from different editions of a workshop, the fifth and eighth. A title score of 97 and exclusion loss of 8 were both high enough. **After inspecting the error**, we ran a second diagnostic vetoing pairs with different publication years. It excluded 312 candidates. No gold pairs in this dataset differ in year. With that restriction, 2,140 correct links and no errors were accepted, 46 proposed links went to review and 84 gold links remained unaccepted. This is a post-hoc diagnostic on the same data, with no held-out claim. Publication and ingestion years can disagree elsewhere.

Use NetworkX for general graph algorithms and established weighted matching. Use Entitybridge when each link needs an auditable removal witness, manual overrides and an explicit abstention policy. These numbers do not estimate performance on person names, dynamic aliases or multi-source clusters. [Machine-readable measurements](results.json).

中文摘要。标题匹配的全局解由 NetworkX 独立验证。将低损失链接送审后仍有一处错配。年份条件是观察错误后做的补充实验，应在其他数据上另行验证。
