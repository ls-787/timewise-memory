"""Check Graphiti's shared-edge decisions in memory and cross-store lineage with NetworkX."""

import argparse
import asyncio
import json
import os
import random
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

os.environ.setdefault("GRAPHITI_TELEMETRY_ENABLED", "false")
import graphiti_core.graphiti as g
import networkx as nx

from forgetplan import plan


def node(name, store, options=None):
    row = dict(id=name, store=store, rev="1")
    if options:
        row["recipes"] = options
    return row


async def graphiti_check(direct):
    episode = SimpleNamespace(
        uuid="forget",
        group_id="sample",
        entity_edges=[n["id"] for n in direct],
        delete=AsyncMock(),
    )
    edges = [
        SimpleNamespace(
            uuid=n["id"],
            group_id="sample",
            episodes=[v[0] for v in n["recipes"]],
            load_fact_embedding=AsyncMock(),
            save=AsyncMock(),
        )
        for n in direct
    ]
    fake = SimpleNamespace(driver=object(), clients=None, max_coroutines=1)
    with (
        patch.object(g.EpisodicNode, "get_by_uuid", AsyncMock(return_value=episode)),
        patch.object(g.EntityEdge, "get_by_uuids", AsyncMock(return_value=edges)),
        patch.object(g, "get_mentioned_nodes", AsyncMock(return_value=[])),
        patch.object(g.Edge, "delete_by_uuids", AsyncMock()) as drop,
        patch.object(g.Node, "delete_by_uuids", AsyncMock()),
    ):
        await g.Graphiti.remove_episode(fake, "forget")
        episode.delete.assert_awaited_once()
        removed = set(drop.await_args.args[1])
        saved = {e.uuid for e in edges if e.save.await_count == 1}
        if not (all("forget" not in e.episodes for e in edges)):
            raise AssertionError(
                "Reference check failed for all(('forget' not in e.episodes for e in edges))"
            )
        return removed, saved


def run():
    disagreements = 0
    rng = random.Random(411)
    roots = ["forget"] + [f"keep{i}" for i in range(7)]
    rows = [node(k, "episode") for k in roots]
    direct = []
    for i in range(96):
        recipes = [["forget"]]
        if i % 3:
            recipes.append([rng.choice(roots[1:])])
        direct.append(node("e" + str(i), "fact", recipes))
    rows.extend(direct)
    removed, saved = asyncio.run(graphiti_check(direct))
    for i in range(320):
        options = []
        for _ in range(rng.randint(1, 3)):
            options.append([r["id"] for r in rng.sample(rows, rng.randint(1, 3))])
        rows.append(
            node("d" + str(i), rng.choice(["embedding", "summary", "index"]), options)
        )
    # Some downstream objects have no connection to the forgotten input.
    rows.extend(node(f"clean{i}", "cache", [[roots[1]]]) for i in range(20))
    graph = nx.DiGraph()
    graph.add_nodes_from(roots)
    recipes = {r["id"]: r.get("recipes", []) for r in rows}
    for key, groups in recipes.items():
        for group in groups:
            graph.add_edges_from((p, key) for p in group)
    touched = nx.descendants(graph, "forget") | {"forget"}
    available = set(roots[1:])
    for k in nx.topological_sort(graph):
        if any(set(xs) <= available for xs in recipes[k]):
            available.add(k)
    rng.shuffle(rows)
    result = plan(dict(scope="sample", nodes=rows, forget=["forget"]))
    disagreements += int(not set(result["quarantine"]) == touched)
    tasks = {t["id"]: t for t in result["work"]}
    disagreements += int(
        not {k for k in tasks if tasks[k]["action"] == "remove"} == touched - available
    )
    disagreements += int(not removed | saved == {n["id"] for n in direct})
    disagreements += int(not all((tasks[k]["action"] == "remove" for k in removed)))
    disagreements += int(not all((tasks[k]["action"] == "rebuild" for k in saved)))
    built = set(graph) - touched
    for t in result["work"]:
        if t["action"] == "rebuild":
            disagreements += int(
                not (
                    set(t["inputs"]) <= built
                    and t["inputs"] in [sorted(group) for group in recipes[t["id"]]]
                )
            )
            built.add(t["id"])
    disagreements += int(not built == available)
    return dict(
        seed=411,
        graphiti_removed=len(removed),
        graphiti_updated=len(saved),
        total=result["summary"],
        descendants_only_would_overremove=len(touched & available),
        disagreements=disagreements,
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
