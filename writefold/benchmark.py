"""Compare LangGraph InMemoryStore single writes, bulk writes and scoped fan-out waves."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from langchain_core.embeddings import Embeddings
from langgraph.store.base import PutOp
from langgraph.store.memory import InMemoryStore

from writefold import Batch


def vector(text):
    return [float(x + 1) for x in hashlib.sha256(text.encode()).digest()[:8]]


class Stub(Embeddings):
    def __init__(self):
        self.documents = 0
        self.cache = None

    def embed_documents(self, texts):
        if self.cache is not None:
            return [self.cache[text] for text in texts]
        self.documents += len(texts)
        return [vector(text) for text in texts]

    def embed_query(self, text):
        return vector(text)


def store(model):
    return InMemoryStore(index=dict(embed=model, dims=8, fields=["text"]))


def put(row):
    return PutOp((row["scope"],), row["key"], row["value"])


def run():
    metadata_or_score_mismatches = 0
    scopes = ["t" + str(i) for i in range(4)]
    ops = []
    for scope in scopes:
        for i in range(192):
            key = f"k{i}"
            ops.append(
                dict(
                    scope=scope,
                    key=key,
                    event=str(i),
                    value=dict(text=f"category {i % 24}", source=str(i)),
                )
            )
            if i % 8 == 0:
                ops.append(
                    dict(
                        scope=scope,
                        key=key,
                        event=key + "updated",
                        value=dict(text=f"category {i % 24 + 1}", source=key),
                    )
                )
            if i % 11 == 0:
                ops.append(dict(scope=scope, key=key, event=key + "deleted", value=None))
    batch = Batch(dict(model="fixture", dimension=8, max_items=9, max_bytes=93, writes=ops))
    sequential = Stub()
    reference = store(sequential)
    for row in ops:
        if row["value"] is None:
            reference.delete((row["scope"],), row["key"])
        else:
            reference.put((row["scope"],), row["key"], row["value"])
    bulk_failure = False
    try:
        store(Stub()).batch([put(r) for r in ops])
    except ValueError as exc:
        if "number of indices" not in str(exc):
            raise
        bulk_failure = True
    worker = Stub()
    receipts = batch.collect(lambda scope, texts: worker.embed_documents(texts))
    waves = batch.waves(receipts)
    adapter = Stub()
    result = store(adapter)
    for wave in waves:
        adapter.cache = {
            r["value"]["text"]: r["vector"] for r in wave["rows"] if r["value"] is not None
        }
        result.batch([put(r) for r in wave["rows"]])
    keys = search_hits = 0
    for scope in scopes:
        for i in range(192):
            key = f"k{i}"
            a = reference.get((scope,), key)
            b = result.get((scope,), key)
            metadata_or_score_mismatches += int(
                not (a.value if a else None) == (b.value if b else None)
            )
            keys += 1
        for q in ["category 2", "category 18", "other topic"]:

            def read(st, scope=scope, q=q):
                return {
                    r.key: (r.value, round(float(r.score), 9))
                    for r in st.search((scope,), query=q, limit=1000)
                }

            a = read(reference)
            b = read(result)
            metadata_or_score_mismatches += int(not a == b)
            search_hits += len(b)
    return dict(
        **batch.plan()["counts"],
        original_documents=sequential.documents,
        bulk_count_error=bulk_failure,
        planned_documents=worker.documents,
        write_waves=len(waves),
        embedding_batches=len(batch.plan()["batches"]),
        keys_compared=keys,
        scored_results_compared=search_hits,
        metadata_or_score_mismatches=metadata_or_score_mismatches,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    result = run()
    if (
        args.verify
        and json.loads(Path(__file__).with_name("results.json").read_text()) != result
    ):
        raise SystemExit("reference results changed")
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
