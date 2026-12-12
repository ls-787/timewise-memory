"""Check disjoint evidence decisions with Graphiti edges and an independent CP-SAT model."""

import os

os.environ["GRAPHITI_TELEMETRY_ENABLED"] = "false"
import argparse
import json
import random
from pathlib import Path

from graphiti_core.edges import EntityEdge
from ortools.sat.python import cp_model

from claimbalance import analyze


def oracle(rows):
    model = cp_model.CpModel()
    pick = [model.new_bool_var(r["id"]) for r in rows]
    for key in sorted({s for r in rows for s in r["sources"]}):
        model.add_at_most_one(pick[i] for i, r in enumerate(rows) if key in r["sources"])
    total = sum(v * r["weight"] for v, r in zip(pick, rows, strict=True))
    net = sum(
        v * r["weight"] * (1 if r["stance"] == "for" else -1)
        for v, r in zip(pick, rows, strict=True)
    )
    engine = cp_model.CpSolver()
    engine.parameters.num_workers = 1

    def best(expr):
        model.maximize(expr)
        if not (engine.solve(model) == cp_model.OPTIMAL):
            raise AssertionError(
                "Reference check failed for engine.solve(model) == cp_model.OPTIMAL"
            )
        return round(engine.objective_value)

    value = best(total)
    model.add(total == value)
    return value, -best(-net), best(net)


def fixture(rng, n):
    episodes = [f"e{i}" for i in range(rng.randint(4, 10))]
    rows = []
    for i in range(rng.randint(8, 24)):
        target = rng.choice(["B7", "C4"])
        edge = EntityEdge(
            uuid=f"r{i}",
            name="desk",
            group_id="demo",
            source_node_uuid=f"u{n}",
            target_node_uuid=target,
            fact=f"desk {target}",
            episodes=rng.sample(episodes, rng.choice([1, 1, 1, 2, 3])),
            created_at="2026-01-01T00:00:00Z",
        )
        d = edge.model_dump(mode="json")
        rows.append(
            dict(
                id=d["uuid"],
                sources=d["episodes"],
                weight=rng.randint(1, 4),
                stance="for" if d["target_node_uuid"] == "B7" else "against",
            )
        )
    return dict(claim=f"u{n}/desk/B7", evidence=rows)


def run():
    decision_changes_after_copies = 0
    cp_sat_mismatches = 0
    rng = random.Random(272)
    checks = edges = changed = ambiguous = sensitive = duplicates = 0
    for n in range(80):
        d = fixture(rng, n)
        out = analyze(d, without_each=True)
        rows = d["evidence"]
        edges += len(rows)
        for key, result in [(None, out["decision"]), *out["without"].items()]:
            candidates = [r for r in rows if key not in r["sources"]]
            cp_sat_mismatches += int(
                not oracle(candidates)
                == (result["weight"], result["minimum"], result["maximum"])
            )
            checks += 1
        net = out["naive_net"]
        status = "for" if net > 0 else "against" if net < 0 else "review"
        changed += int(status != out["decision"]["status"])
        ambiguous += int(out["decision"]["minimum"] != out["decision"]["maximum"])
        sensitive += int(bool(out["sensitive"]))
        copies = [dict(rows[0], id=f"copy-{i}") for i in range(20)]
        twin = analyze(dict(d, evidence=rows + copies))
        fields = ("weight", "minimum", "maximum", "status")
        decision_changes_after_copies += int(
            not all((out["decision"][k] == twin["decision"][k] for k in fields))
        )
        duplicates += int(
            (twin["naive_net"] > 0) - (twin["naive_net"] < 0) != (net > 0) - (net < 0)
        )
    return dict(
        seed=272,
        claims=80,
        graphiti_edges=edges,
        cp_sat_scenarios=checks,
        differences_from_naive=changed,
        variable_signed_optima=ambiguous,
        sensitive_to_one_source=sensitive,
        naive_sign_changes_after_copies=duplicates,
        decision_changes_after_copies=decision_changes_after_copies,
        cp_sat_mismatches=cp_sat_mismatches,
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
