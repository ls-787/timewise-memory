# Does the collection still describe the same memories after an update?

Use Python 3.13. Only the comparison needs [Chroma](https://github.com/chroma-core/chroma) 1.5.9 and [LangGraph's store types](https://github.com/langchain-ai/langgraph/tree/main/libs/checkpoint/langgraph/store) from langgraph-checkpoint 4.3.2. The example uses an ephemeral collection, fixed dummy vectors and no embedding service.

```sh
python -m venv .bench
. .bench/bin/activate
python -m pip install -r requirements-bench.txt
python benchmark.py --verify
```

## Reference path and controls

Serialize 384 actual LangGraph Items with nested values, duplicated keys across namespaces, some long Unicode text and a typed optional flag. All are synthetic. Namespace pairs deliberately collide when joined with slashes. Pass the values through Chroma's metadata validator. Then insert the compiled metadata and supplied embeddings, get every row, verify against the manifest, decode and reconstruct Items. Check both the exact normalized JSON and the resulting Item set. Check ten language and flag combinations against an independent scan of the original values.

| Observation | Count |
| --- | ---: |
| Direct nested value rejected by metadata validation | 384 |
| Distinct identities lost by a slash join | 192 |
| Lost identities with structured key hashing | 0 |
| Items reconstructed through Chroma | 384 |
| Records with external content at a 750-byte budget | 77 |
| Largest encoded metadata object in bytes | 528 |
| Filter result sets differing from expected | 0 / 10 |

## Remove a flag from all source records

Run two more upserts. First omit the old projection key in the update. The old value remains on **288 rows** with formerly present flags. Reconciliation finds them. Next include the missing-value token for every row. No rows differ, all 384 match the missing flag query and the updated snapshot decodes exactly. See [results](results.json).

The slash join and partial projection are controls for common adapter mistakes. Neither is required by LangGraph or Chroma. A complete JSON string is simpler if no fields need filtering and size is unconstrained. Chroma handles vector search, server persistence and richer native operators. Memorycodec adds a deterministic reversible representation, spill threshold, exact scalar equality and a collection-wide audit for that specific boundary. This does not measure embedding recall, network limits, throughput or concurrent changes.

中文摘要。用真实 LangGraph Item 和本地 Chroma 验证 384 条合成记录。省略更新字段后有 288 条旧状态残留，显式编码缺失状态后为零。预设的命名冲突和删除比例不能代表生产分布。
