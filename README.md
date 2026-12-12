# Memory updates, identity and history

**记忆更新、身份与历史** · [MIT](LICENSE) · Python 3.9+ · Standard library at runtime

**What did the agent know when it answered?** Follow a fact through late updates, revisions and derived memories. The tools operate on local exports and make the evidence behind each decision inspectable.

智能体作答时究竟知道什么？从迟到的事实、后续更正到派生记忆，逐项核对当时可见的信息。工具可独立安装，使用本地数据，无需提供模型密钥。

## Choose a tool · 按场景选择

| Project | Use it to… | 使用场景 |
| --- | --- | --- |
| [Factwindow](factwindow/) · [Evidence](factwindow/BENCHMARK.md) | Replay what an agent knew about a past or future fact with an append-only SQLite ledger and interval timelines. | 用双时间 SQLite 账本回放当时已知的事实，保留修订证据、空档和冲突。 |
| [Retirecheck](retirecheck/) · [Evidence](retirecheck/BENCHMARK.md) | Audit proposed graph memory retirements and preserve the remainder of temporary overrides. | 检查关系失效候选的误选和漏选，在临时覆盖结束后续接旧关系。 |
| [Memorypatch](memorypatch/) · [Evidence](memorypatch/BENCHMARK.md) | Merge concurrent memory snapshots while preserving evidence sets and requiring decisions on coupled edits. | 三方合并智能体记忆快照，保留证据集合并逐项审查相互依赖的修改。 |
| [Forgetplan](forgetplan/) · [Evidence](forgetplan/BENCHMARK.md) | Trace a forgotten episode through facts, summaries and caches, then check the revisions used for reconstruction. | 规划遗忘一次会话后需要移除、隔离或重建的派生记忆，并校验版本回执。 |
| [Retrievallane](retrievallane/) · [Evidence](retrievallane/BENCHMARK.md) | Compile scoped Qdrant filters and audit which memories disappear when a top-k limit runs too early. | 把租户、项目、会话、有效期和允许或拒绝规则编译成 Qdrant 查询，核对召回顺序与漏召回原因。 |
| [Memorycodec](memorycodec/) · [Evidence](memorycodec/BENCHMARK.md) | Round-trip LangGraph items through Chroma metadata with typed filters, bounded inline content and a verifiable snapshot manifest. | 在 LangGraph 与 Chroma 之间迁移嵌套记忆，保留缺失值语义，按字节外置大记录并定位回读差异。 |
| [Decaydesk](decaydesk/) · [Evidence](decaydesk/BENCHMARK.md) | Replay memory TTLs, split mixed-refresh batches and measure stale reads separately from delayed storage reclamation. | 重放记忆续期与清扫策略，分开统计非预期续期、过期命中和实际占用时长。 |
| [Entitybridge](entitybridge/) · [Evidence](entitybridge/BENCHMARK.md) | Match memory identities across two catalogs and show the best alternative if any proposed link is forbidden. | 对两套记忆目录做一一归并，用禁用每条配对后的全局替代方案量化歧义，保留人工确认和排除项。 |

## Run one example · 快速上手

```sh
git clone https://github.com/ls-787/timewise-memory.git
cd timewise-memory/factwindow
python factwindow.py replay example.json
python -m unittest -v
```

Each directory is a complete Python distribution with a command, importable module, sample input, documentation and local tests. Run `python -m pip install .` inside the chosen directory to install only that tool. Direct Git installation commands are in the individual READMEs. There is no PyPI release requirement.

每个目录都可独立使用。可直接运行示例，也可以在所需的子目录内执行 `python -m pip install .`。所有示例均使用合成数据，运行时无需 API 密钥。

## Reproduce, report, contribute

From the repository root, run `python verify.py` to execute every project's test suite in a separate process. Each project links to the upstream documentation or discussion that shaped its design. These are independent implementations. A reported issue is a useful test scenario even after its upstream fix.

When reporting a failure, include the tool name, Python version, expected result and a minimal synthetic example. Remove credentials, personal data and private conversation content. New behavior should include a regression test and a stated boundary.

[MIT license](LICENSE) · Copyright © 2026 ls-787
