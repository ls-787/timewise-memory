"""Evaluate compiled filters using the local Qdrant implementation, with exact dot-product ranking."""

import argparse
import json
import random
from pathlib import Path

from qdrant_client import QdrantClient, models

from retrievallane import audit, payload, qdrant_filter


def run():
    full_ranking_disagreements = 0
    rng = random.Random(719)
    client = QdrantClient(":memory:")
    client.create_collection(
        "sample", vectors_config=models.VectorParams(size=2, distance=models.Distance.DOT)
    )
    records = []
    points = []
    audience = ["all", "team:ops", "team:eng", "user:u", "user:v"]
    for i in range(1152):
        since = rng.choice([0, 1, 7, 14])
        row = dict(
            id=str(i),
            tenant=rng.choice("ab"),
            project=rng.choice("xy"),
            agent=rng.choice(["*", "*", "one", "two"]),
            session=rng.choice(["*", "*", "*", "r", "s"]),
            allow=rng.sample(audience, rng.randint(1, 3)),
            deny=rng.sample(audience, int(rng.random() < 0.22)),
            since=since,
            until=rng.choice([None, None, since + 8]),
            live=rng.random() > 0.06,
        )
        records.append(row)
        points.append(
            models.PointStruct(
                id=i, vector=[float(i), float((i * 59) % 1153)], payload=payload(row)
            )
        )
    client.upsert("sample", points)
    counts = {str(d): 0 for d in (5, 25, 100)}
    desired = 0
    complete = 0
    ranks = []
    visible = 0
    for _ in range(72):
        c = dict(
            tenant=rng.choice("ab"),
            project=rng.choice("xy"),
            user=rng.choice(["u", "v"]),
            teams=rng.choice([[], ["ops"], ["eng"], ["ops", "eng"]]),
            session=rng.choice("rs"),
            agent=rng.choice(["one", "two"]),
            at=rng.choice([1, 7, 8, 9, 15, 22]),
        )
        # An integer secondary key prevents tied dot products in float32.
        query = rng.choice([[1.0, 0.0], [-1.0, 0.0], [1.0, 2048.0], [1.0, -2048.0]])
        order = sorted(
            range(len(records)),
            key=lambda j: -(query[0] * j + query[1] * ((j * 59) % 1153)),
        )
        ranked = [records[j] for j in order]
        answer = client.query_points(
            "sample",
            query=query,
            query_filter=models.Filter.model_validate(qdrant_filter(c)),
            limit=len(records),
            with_payload=False,
        ).points
        actual = [str(p.id) for p in answer]
        truth = audit(dict(request=c, ranked=ranked, k=len(records)))["top"]
        full_ranking_disagreements += int(not actual == truth)
        visible += len(actual)
        desired += len(truth[:5])
        if len(truth) >= 5:
            complete += 1
        for d in counts:
            check = audit(
                dict(request=c, ranked=ranked, k=5, depth=int(d), returned=actual[:5])
            )
            if not (check["exact"] and not check["returned_issues"]):
                raise AssertionError(
                    "Reference check failed for check['exact'] and (not check['returned_issues'])"
                )
            counts[d] += len(check["post_filter"])
            if d == "5" and check["required_depth"] is not None:
                ranks.append(check["required_depth"])
    # Dropping an empty deny list would make a negative match alone insufficient.
    client.create_collection(
        "shapes", vectors_config=models.VectorParams(size=2, distance=models.Distance.DOT)
    )
    candidate = payload(
        dict(
            id="context",
            tenant=c["tenant"],
            project=c["project"],
            agent="*",
            session="*",
            allow=["all"],
            deny=[],
            since=0,
            until=None,
            live=True,
        )
    )
    variants = [candidate] + [
        {k: v for k, v in candidate.items() if k != d} for d in candidate if d != "id"
    ]
    client.upsert(
        "shapes",
        [
            models.PointStruct(id=i, vector=[1.0, 0.0], payload=v)
            for i, v in enumerate(variants)
        ],
    )
    flt = qdrant_filter(c)

    def matching(f):
        return [
            p.id
            for p in client.query_points(
                "shapes",
                query=[1.0, 0.0],
                query_filter=models.Filter.model_validate(f),
                limit=99,
            ).points
        ]

    covered = matching(flt)
    if 0 not in covered:
        raise AssertionError("Reference check failed for matching(flt) == [0]")
    flt["must"] = [x for x in flt["must"] if x["key"] != "deny"]
    control = matching(flt)
    if not (len(control) == 2):
        raise AssertionError("Reference check failed for len(control) == 2")
    client.close()
    return dict(
        seed=719,
        contexts=72,
        objects=len(records),
        visible_memberships=visible,
        full_ranking_disagreements=full_ranking_disagreements,
        filled_queries=complete,
        filter_before_limit_hits=desired,
        limit_before_filter_hits=counts,
        minimum_sufficient_global_depth=max(ranks),
        dropped_fields=len(variants) - 1,
        missing_field_matches=len(set(covered) - {0}),
        without_deny_marker_matches=len(control) - 1,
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
