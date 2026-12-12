"""Round-trip real LangGraph Item objects through an ephemeral Chroma collection."""

import os

os.environ["ANONYMIZED_TELEMETRY"] = "False"
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import chromadb
from chromadb.api.types import validate_metadata
from langgraph.store.base import Item

from memorycodec import encoded, facet, pack, reconcile, unpack


def run():
    client = chromadb.EphemeralClient(
        settings=chromadb.Settings(anonymized_telemetry=False)
    )
    col = client.create_collection("profiles", embedding_function=None)
    date = datetime(2026, 2, 15, tzinfo=timezone.utc)
    records = []
    invalid = 0
    for i in range(384):
        person = str(i // 2)
        ns = ("group/" + person, "notes") if i % 2 else ("group", person + "/notes")
        vals = dict(
            details={"lang": ("zh" if i % 3 else "en")},
            notes="记忆" * (100 if i % 5 == 0 else 1),
        )
        if i % 4:
            vals["flag"] = [True, "true", None, 1][i % 4]
        item = Item(
            namespace=ns, key="preferred", value=vals, created_at=date, updated_at=date
        )
        try:
            validate_metadata(item.value)
        except ValueError:
            invalid += 1
        records.append(item.dict())
    naive = len({"/".join(v["namespace"] + [v["key"]]) for v in records})
    fields = {"lang": "/details/lang", "state": "/flag"}
    b = pack(records, fields, 750)

    def write(rows):
        col.upsert(
            ids=[r["id"] for r in rows],
            metadatas=[r["metadata"] for r in rows],
            embeddings=[[1.0, 0.0] for _ in rows],
        )

    def observe():
        result = col.get(include=["metadatas"])
        return [
            dict(id=i, metadata=m)
            for i, m in zip(result["ids"], result["metadatas"], strict=True)
        ]

    write(b["rows"])
    observed = observe()
    restored = unpack(dict(b, rows=observed), b["root"])
    if not (sorted(map(encoded, restored)) == sorted(map(encoded, records))):
        raise AssertionError(
            "Reference check failed for sorted(map(encoded, restored)) == sorted(map(encoded, records))"
        )
    if not ({Item(**rec) for rec in restored} == {Item(**rec) for rec in records}):
        raise AssertionError(
            "Reference check failed for {Item(**rec) for rec in restored} == {Item(**rec) for rec in records}"
        )
    comparisons = 0
    for token in (facet(), facet(True), facet(None), facet("true"), facet(1)):
        for lang in ("zh", "en"):
            ids = set(
                col.get(
                    where={"$and": [{"f_state": token}, {"f_lang": facet(lang)}]},
                    include=[],
                )["ids"]
            )
            expected = {
                row["id"]
                for rec, row in zip(records, b["rows"], strict=True)
                if rec["value"]["details"]["lang"] == lang
                and (facet(rec["value"]["flag"]) if "flag" in rec["value"] else facet())
                == token
            }
            if not (ids == expected):
                raise AssertionError("Reference check failed for ids == expected")
            comparisons += 1
    # Simulate an exporter that omits a previously present field on update.
    altered = [
        {**v, "value": {k: w for k, w in v["value"].items() if k != "flag"}}
        for v in records
    ]
    new = pack(altered, fields, 750)
    write(
        [
            {
                "id": r["id"],
                "metadata": {k: v for k, v in r["metadata"].items() if k != "f_state"},
            }
            for r in new["rows"]
        ]
    )
    stale = len(reconcile(new, observe())["changed"])
    write(new["rows"])
    fixed = reconcile(new, observe())
    if not (not any(fixed.values())):
        raise AssertionError("Reference check failed for not any(fixed.values())")
    if not (len(col.get(where={"f_state": facet()}, include=[])["ids"]) == len(records)):
        raise AssertionError(
            "Reference check failed for len(col.get(where={'f_state': facet()}, include=[])['ids']) == len(records)"
        )
    if not (
        sorted(map(encoded, unpack(dict(new, rows=observe()))))
        == sorted(map(encoded, altered))
    ):
        raise AssertionError(
            "Reference check failed for sorted(map(encoded, unpack(dict(new, rows=observe())))) == sorted(map(encoded, altered))"
        )
    client.delete_collection("profiles")
    return dict(
        records=len(records),
        raw_metadata_rejections=invalid,
        slash_join_collisions=len(records) - naive,
        id_collisions=len(records) - len(observed),
        round_trips=len(restored),
        sidecar=len(b["sidecar"]),
        max_metadata_bytes=max(len(encoded(r["metadata"])) for r in observed),
        filter_comparisons=comparisons,
        stale_after_omission=stale,
        stale_after_full_projection=len(fixed["changed"]),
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
