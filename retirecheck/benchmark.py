"""Run Graphiti's actual date helper on clean candidates and deliberately noisy proposals."""

import argparse
import json
import os
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

os.environ.setdefault("GRAPHITI_TELEMETRY_ENABLED", "false")
from graphiti_core.edges import EntityEdge
from graphiti_core.utils.maintenance.edge_operations import resolve_edge_contradictions

from retirecheck import project, review


def day(i):
    return datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(days=i)


def edge(uid, start, stop, target, actor="user"):
    return EntityEdge(
        uuid=uid,
        group_id="team",
        source_node_uuid=actor,
        target_node_uuid=target,
        name="desk",
        fact=uid,
        created_at=day(1),
        valid_at=day(start),
        invalid_at=day(stop) if stop else None,
    )


def export(record):
    return record.model_dump(mode="json")


def run():
    clean_date_disagreements = 0
    rng = random.Random(8)
    projected = extra = missing = days = dated = cd = 0
    for _ in range(360):
        left = rng.randrange(0, 4)
        new_start = rng.randrange(4, 13)
        new_end = rng.choice([None, rng.randrange(14, 22)])
        old_end = rng.choice([None, rng.randrange(5, 25)])
        old = edge("old", left, old_end, "a")
        current = edge("new", new_start, new_end, "b")
        req = dict(
            existing=[export(old)],
            incoming=export(current),
            proposed=[],
            policy={"desk": "one"},
        )
        eligible = old_end is None or old_end > new_start
        if eligible:
            req["proposed"] = ["old"]
        report = review(req)
        if not (report["ready"]):
            raise AssertionError("Reference check failed for report['ready']")
        action = report["decisions"][0]["action"]
        result = project(req, report["token"])
        modified = resolve_edge_contradictions(current, [old])
        clean_date_disagreements += int(
            not bool(modified) == (action in ("split", "trim")) == eligible
        )
        if eligible:
            clean_date_disagreements += int(not old.invalid_at == day(new_start))
            clean_date_disagreements += int(
                not datetime.fromisoformat(result["edges"][0]["invalid_at"])
                == old.invalid_at
            )
            dated += 1
            omission = review({**req, "proposed": []})
            if not (omission["missing"] == ["old"]):
                raise AssertionError(
                    "Reference check failed for omission['missing'] == ['old']"
                )
            missing += 1
        projected += int(action == "split")
        for t in range(27):
            expected = (
                "b"
                if new_start <= t and (new_end is None or t < new_end)
                else ("a" if left <= t and (old_end is None or t < old_end) else None)
            )
            active = [
                r["target_node_uuid"]
                for r in result["edges"]
                if datetime.fromisoformat(r["valid_at"]) <= day(t)
                and (
                    not r.get("invalid_at")
                    or day(t) < datetime.fromisoformat(r["invalid_at"])
                )
            ]
            if not (active == ([] if expected is None else [expected])):
                raise AssertionError(
                    "Reference check failed for active == ([] if expected is None else [expected])"
                )
            days += 1
        wrong = edge("not_same", left, None, "other", actor="unrelated")
        noisy = {
            **req,
            "existing": [*req["existing"], export(wrong)],
            "proposed": [*req["proposed"], "not_same"],
        }
        checked = review(noisy)
        if not (checked["unexpected"] == ["not_same"] and not checked["ready"]):
            raise AssertionError(
                "Reference check failed for checked['unexpected'] == ['not_same'] and (not checked['ready'])"
            )
        extra += 1
        cd += len(resolve_edge_contradictions(current, [wrong]))
    return dict(
        fixtures=360,
        clean_date_disagreements=clean_date_disagreements,
        retirements=dated,
        temporary_continuations=projected,
        effective_day_checks=days,
        missing_retirements_blocked=missing,
        foreign_candidates_blocked=extra,
        foreign_edges_retired_if_supplied_to_date_helper=cd,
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
