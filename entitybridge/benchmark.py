"""Check match and abstention decisions on the labeled DBLP-ACM data."""

import argparse
import csv
import hashlib
import json
import re
import subprocess
from pathlib import Path

import networkx as nx
from rapidfuzz import fuzz, process

from entitybridge import reconcile

FILES = {
    "ACM.csv": "572f5ae4d40f64b6b58d290aaf7a06c21ddce7c0cfc2853a1579d95bf7c20c47",
    "DBLP2.csv": "1f77ff9b5a3ebe42642e8c700f855521dd9ad3c474c6d98ae7038964f7d83d0d",
    "DBLP-ACM_perfectMapping.csv": "f03c3610f3e32440fc9e4c936d14fedb9efb51195a3d536d30c97486a3f29001",
}
BASE = "https://raw.githubusercontent.com/usc-isi-i2/rltk-experimentation/34b6958f52f5d5c4e336e6da49ef38a323aaba5e/datasets/DBLP-ACM/"


def fetch(path):
    path.mkdir(parents=True, exist_ok=True)
    for name, expected in FILES.items():
        out = path / name
        if not out.exists():
            blob = subprocess.check_output(
                ["curl", "-fsSL", "--max-time", "60", BASE + name]
            )
            if hashlib.sha256(blob).hexdigest() != expected:
                raise ValueError(name)
            with out.open("xb") as f:
                f.write(blob)


def read(path, file):
    data = path / file
    if hashlib.sha256(data.read_bytes()).hexdigest() != FILES[file]:
        raise ValueError(file)
    with data.open("r", encoding="latin1", newline="") as f:
        return list(csv.DictReader(f))


def run(path):
    disabled_edge_disagreements = 0

    def names(file):
        return {
            row["id"]: " ".join(re.findall(r"[a-z0-9]+", row["title"].lower()))
            for row in read(path, file)
        }

    left = names("DBLP2.csv")
    right = names("ACM.csv")
    labels = {(r["idDBLP"], r["idACM"]) for r in read(path, "DBLP-ACM_perfectMapping.csv")}
    if not (len(labels) == len({a for a, b in labels}) == len({b for a, b in labels})):
        raise AssertionError(
            "Reference check failed for len(labels) == len({a for a, b in labels}) == len({b for a, b in labels})"
        )
    floor = 78
    triples = []
    for a, s in left.items():
        for _, value, b in process.extract_iter(
            s, right, scorer=fuzz.ratio, score_cutoff=floor
        ):
            score = round(value)
            if score > floor:
                triples.append([a, b, score])
    data = dict(left=list(left), right=list(right), scores=triples, floor=floor, review=4)
    plan = reconcile(data)
    graph = nx.Graph()
    direct = set()
    for a, b, s in triples:
        graph.add_edge((0, a), (1, b), weight=s - floor)
        direct.add((a, b))
    closure = set()
    witness = {tuple(v["pair"]): v["loss"] for v in plan["alternatives"]}
    gain = checks = 0

    def score(g):
        return sum(g[u][v]["weight"] for u, v in nx.max_weight_matching(g, weight="weight"))

    for comp in nx.connected_components(graph):
        group = graph.subgraph(comp).copy()
        best = score(group)
        gain += best
        closure.update((a, b) for i, a in comp if i == 0 for j, b in comp if j == 1)
        for u, v in list(group.edges):
            (i, a), (j, b) = sorted([u, v])
            if (a, b) in witness:
                alt = group.copy()
                alt.remove_edge(u, v)
                disabled_edge_disagreements += int(not witness[a, b] == best - score(alt))
                checks += 1
    if not (gain == plan["gain"] and checks == len(plan["proposed"])):
        raise AssertionError(
            "Reference check failed for gain == plan['gain'] and checks == len(plan['proposed'])"
        )

    def metrics(selection):
        predicted = set(map(tuple, selection))
        return dict(
            correct=len(predicted & labels),
            false_links=len(predicted - labels),
            missed=len(labels - predicted),
        )

    # Post-hoc diagnostic. Year labels are additional metadata, never part of title ranking.
    year_l = {r["id"]: r["year"] for r in read(path, "DBLP2.csv")}
    year_r = {r["id"]: r["year"] for r in read(path, "ACM.csv")}
    incompatible = [[a, b] for a, b, _ in triples if year_l[a] != year_r[b]]
    with_year = reconcile({**data, "cannot": incompatible})
    return dict(
        year_diagnostic=dict(
            excluded=len(incompatible),
            gold_with_different_year=sum(year_l[a] != year_r[b] for a, b in labels),
            accepted=metrics(with_year["accepted"]),
            review_size=len(with_year["review"]),
        ),
        dblp=len(left),
        acm=len(right),
        gold=len(labels),
        candidate_edges=len(triples),
        threshold_pairs=metrics(direct),
        component_closure=metrics(closure),
        proposed=metrics(plan["proposed"]),
        accepted=metrics(plan["accepted"]),
        correct_under_review=metrics(plan["review"])["correct"],
        review_size=len(plan["review"]),
        blocks=plan["blocks"],
        networkx_gain=gain,
        networkx_loss_checks=checks,
        disabled_edge_disagreements=disabled_edge_disagreements,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--verify", action="store_true")
    p.add_argument("path", type=Path)
    p.add_argument("--fetch", action="store_true")
    args = p.parse_args()
    if args.fetch:
        fetch(args.path)
    result = run(args.path)
    if (
        args.verify
        and json.loads(Path(__file__).with_name("results.json").read_text()) != result
    ):
        raise SystemExit("reference results changed")
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
