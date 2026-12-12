# Memorycodec

Round-trip LangGraph items through Chroma metadata with typed filters, bounded inline content and a verifiable snapshot manifest.

[中文入口](../README.zh-CN.md) · [Comparison and trade-offs](BENCHMARK.md) · [Compatibility](../CHANGELOG.md)

## Try it

Run the example from this directory with Python 3.9 or later. It uses only the standard library.

```sh
python memorycodec.py pack example.json --fields example-fields.json --limit 400
```

Selected output from the bundled example, using dotted paths and zero-based array indices.

```json
{
  "manifest.schema.limit": 400,
  "rows.0.metadata.mc_body": "@",
  "rows.1.metadata.f_status": "m"
}
```

Install only this tool in a virtual environment. The installed command includes the sample files. [Pinned installation](../INSTALL.md) is available for reproducible runs.

```sh
python -m pip install 'git+https://github.com/ls-787/timewise-memory.git#subdirectory=memorycodec'
memorycodec --demo
```

## Carry a profile without losing its shape

```python
from memorycodec import read, pack, unpack, reconcile, encoded, facet

items = read("example.json")
batch = pack(items, read("example-fields.json"), limit=400)
assert len(batch["sidecar"]) == 2
assert batch["rows"][1]["metadata"]["f_status"] == facet()
assert batch["rows"][1]["metadata"]["f_language"] == facet(None)
assert sorted(map(encoded, unpack(batch))) == sorted(map(encoded, items))
change = reconcile(batch, batch["rows"][:1])
assert change["missing"] == [batch["rows"][1]["id"]]
```

Each input record is an `Item.dict()` export with a nonempty array of namespace segments, key, value object, created_at and updated_at. Both times need seconds, a known UTC offset and at most six fractional digits. Extra JSON fields survive. Identity is a digest of the structured namespace and key. Two paths can contain the same slashes without aliasing. Decoding returns records ordered by storage ID, with JSON whitespace and object key order normalized.

## Move and check a complete snapshot

```sh
python memorycodec.py pack example.json --fields example-fields.json --limit 400 > bundle.json
python memorycodec.py unpack bundle.json > restored.json
python memorycodec.py repack bundle.json --fields example-fields.json --limit 2048 > next.json
```

1. Keep `manifest` and `sidecar` in trusted storage. Save `root` separately to detect changes to the snapshot. This digest is an integrity check without authentication. All files, including index metadata, may contain private values.
2. Send each `id` and its complete `metadata` with your own embedding. Use a dedicated collection and a single schema per snapshot. Keep the same fields on each upsert. Changing fields or budget calls for a fresh collection. A repack always verifies the source and applies the new schema, with no fields selected unless specified.
3. Read back every ID and its metadata at a consistent point in time. Build a list of `{"id": "...", "metadata": {...}}` rows. Run `memorycodec reconcile bundle.json --rows observed.json --root DIGEST` to identify missing, changed and extra IDs. Exit 1 means differences. Duplicate IDs, malformed input and integrity failures exit 2.
4. To verify contents, substitute the observed rows into the saved bundle and call `unpack(bundle, saved_root)`. Reconciliation alone checks metadata. Unpacking also verifies every spilled record and regenerates the projections. See the [executable Chroma integration](benchmark.py) and [reference results](BENCHMARK.md).

### When the backend returns no metadata

A row such as `{"id":"known-id","metadata":null}` means a key was returned without its metadata. For a known ID this is a comparable change, reported in `changed` with exit 1. An unknown ID appears in `extra`. A row with no `metadata` field, a list or another scalar in its place is malformed and exits 2. An empty object is valid metadata that still differs from the expected projection. Full unpacking rejects every metadata difference.

## Encoding contract

Facet names match `[a-z][a-z0-9_]{0,39}`. Use JSON Pointers relative to `value` with `~0` and `~1` escaping and decimal array indices. An unresolved path maps to `facet()`. Null, false, 0, 0.0 and "0" have distinct tokens. Use `where={"f_language": facet("en")}` for exact equality. Objects and lists cannot be projected whole. Range filters need another representation.

The byte bound applies to compact, ASCII-escaped sorted JSON for each metadata object. Overflows move the full record to the content-addressed sidecar. Oversize projections still fail. Provider wire limits and embedding sizes are separate. Budget enough RAM for the full batch. Encoding work scales with total serialized size, pointer depths and sorting of keys. This package never connects to a store or manages vector revisions.

## Background and tests

Chroma accepts embeddings and metadata without documents. Its metadata format motivates explicit projections for nested values. [Read the source context](https://docs.trychroma.com/docs/collections/add-data).

```sh
python -m unittest -v test_memorycodec.py
```

[MIT](LICENSE) · [All tools in this collection](../README.md)
