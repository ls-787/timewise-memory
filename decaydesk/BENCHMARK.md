# When do two reads in the same scope change one another?

[LangGraph issue 8806](https://github.com/langchain-ai/langgraph/issues/8806) describes conflicting TTL flags in a batch. Measure the concrete behavior of **langgraph-checkpoint-sqlite 3.2.0** with refresh_on_read enabled. For a fixed-TTL control, use [cachetools.TTLCache 8.0.5](https://cachetools.readthedocs.io/en/stable/). Future adapter versions may change these results.

```sh
python3.13 -m venv .bench
. .bench/bin/activate
python -m pip install -r requirements-bench.txt
python benchmark.py --verify
```

## Workload

Write 54 keys across three scopes, all with TTL 13 minutes. Drive 120 batches of 13 gets, with a sweep before each ninth batch. Three keys are always read and the remaining ten are sampled with seed 199. Two hot keys always opt out of refresh. Byte counts are synthetic weights. The adapter uses an in-memory database and a controlled SQLite clock. Replace only the wall-clock deadline at insertion with the fixed starting time plus TTL. Perform actual reads, deadline updates and sweeps. No worker threads.

In one run send the whole batch. In the second, send index groups from `split_batch` sequentially at the same simulated time. Check every hit or miss and resulting deadline against the simulator. Check swept totals. Both modes matched **1,560 / 1,560** observations each. The fixed policy agreed on **1,560 / 1,560** cache lookups. Only these behaviors are checked against the libraries. The strict and capped rows are simulated policies.

| Policy | Hits | Hit at or past expiry | Unrequested extensions | Resident byte-minutes |
| --- | ---: | ---: | ---: | ---: |
| Whole batch, deferred | 1,202 | 61 | 621 | 863,718 |
| Split batch, deferred | 611 | 87 | 0 | 452,835 |
| Per item, strict | 381 | 0 | 0 | 292,962 |
| Strict + age limit 30 | 252 | 0 | 0 | 252,648 |
| Fixed lifetime, strict | 156 | 0 | 0 | 174,474 |

Splitting required 120 extra calls and removed unrequested extensions. **Stale hits increased** as more records passed their deadline before the next sweep. Shorter residence can leave more stale opportunities within that window. A strict read check changes that separate behavior. [Full counters](results.json) include revivals and expired byte-minutes.

Choose the store for actual persistence and batching. Use this simulator for counterfactuals before a rollout, especially if retention matters more than a raw hit count. It covers integer ticks, explicit gets and one adapter configuration. Concurrency, real elapsed time between requests, workload feedback, sweep failures and physical disk usage require separate measurement.

中文摘要。实际 SQLite 两组各核对 1,560 次命中和截止时间。混合批次拆分后，非预期续期消失，但过期读取从 61 次增加到 87 次。建议分别检验可见性与清扫时机。
