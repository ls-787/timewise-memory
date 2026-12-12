# Does sharing an embedding lose one of the records?

[LangGraph issue 8822](https://github.com/langchain-ai/langgraph/issues/8822) reports a count mismatch when different items have identical indexed text. The pinned test uses LangGraph's real `InMemoryStore` and LangChain's embeddings protocol. A local deterministic eight-dimensional hash embedding replaces the network. Each model call has a stable one-vector-per-input contract.

```sh
python3.13 -m venv .bench
. .bench/bin/activate
python -m pip install -r requirements-bench.txt
python benchmark.py --verify
```

## Same event stream, three write paths

Generate 192 keys in each of four scopes, repeat 24 text categories, update every eighth key and drop every eleventh. This deliberately duplicate-heavy mix contains 936 events. Index the single text field and retain source metadata per key. Use langgraph-checkpoint 4.3.2 and langchain-core 1.9.4.

| Path | Document inputs embedded | Outcome |
| --- | ---: | --- |
| Sequential store puts and deletes | 864 | Complete reference |
| One bulk batch | — | Vector/index count error in this version |
| Fold, embed per scope, fan out | 84 | Same final values and scored membership |

Replacing superseded writes and omitting deleted ones leaves 696 puts and 72 deletes. Sharing exact texts **within** each scope removes 612 more embedding inputs. Twelve embedding batches feed 60 conflict-free write waves. The adapter serves already calculated vectors to the store. The test compares all 768 keys and the maps from key to value and cosine score for three queries per scope. All 2,088 scored entries agree to nine decimal places. Tie order and creation/update timestamps are excluded. [Raw counters](results.json).

The sequential path is preferable when prior writes have observable effects or readers interleave. The test starts with empty stores and demonstrates final-state equivalence for a single indexed text field. It makes no claim about secondary index invalidation on pre-existing records, provider billing, model quality, throughput or a future version of the backend. The indexed batch method is adapter-specific and can change. Use [the explicit integration](benchmark.py) as a contract test for your installed version.

中文摘要。重复文本较多的合成测试中，实际 LangGraph 后端的 768 个键和 2,088 条带分数检索结果一致。没有比较时间戳、平分次序、延迟或费用。
