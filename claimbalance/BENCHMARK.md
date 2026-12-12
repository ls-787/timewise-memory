# Do copied sources change the decision?

[Graphiti's duplicate-edge discussion](https://github.com/getzep/graphiti/issues/1872) motivates testing episode overlap. We serialize 1,305 real Graphiti EntityEdge objects populated with synthetic episode lists. For this binary fixture only, the two different targets of a single-valued desk relation correspond to opposing statements. The benchmark assigns positive weights 1–4. Neither those weights nor the decision rule come from Graphiti.

```sh
python3.13 -m venv .bench
. .bench/bin/activate
python -m pip install -r requirements-bench.txt
python benchmark.py --verify
```

## Independent optimization control

For every evidence item create a binary variable in [OR-Tools CP-SAT](https://developers.google.com/optimization/cp/cp_example). Constrain the sum of selected variables at each source to at most one. Maximize weight, fix that optimum and separately maximize and minimize the signed sum. Require all three solver statuses to be optimal. Compare all three objectives to the standalone solver for all 80 claims and again after omitting each source and every item referring to it.

| Check with seed 272 | Observed |
| --- | ---: |
| Base and leave-one-source-out scenarios | 612 |
| Disagreements with CP-SAT | 0 |
| Decisions differing from the raw signed sum | 34 / 80 |
| Different signed optima at equal total weight | 47 / 80 |
| Status sensitive to removal of at least one source | 47 / 80 |

## Copied evidence

For each claim append 20 more copies of its first record with fresh IDs and the same source set. Raw summation changes sign category in 26 cases. The maximum independent weight, both signed endpoints and the status stay unchanged for all 80. Witness IDs can change. [Full measurements](results.json).

Use CP-SAT for extra constraints or larger mixed objectives. Use Claimbalance for self-contained provenance review, tied witnesses and sensitivity checks from a small JSON file. The experiment demonstrates how one chosen policy behaves. It supplies no evidence about real-world truth, weight calibration or how often sources are correlated. Missing dependencies can still make copied claims appear independent.

中文摘要。独立 CP-SAT 建模核对 612 个情形。给首条记录重复增加 20 份副本，简单加总改变了 26 个判断，按来源互斥的分数范围没有变化。这是合成压力测试，未验证事实真伪。
