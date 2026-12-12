"""Reconcile two catalogs of memory IDs with exact assignment and review witnesses."""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable, Optional, Sequence

Pair = tuple[str, str]
Weights = dict[Pair, int]


def _ids(raw: Any) -> set[str]:
    if (
        not isinstance(raw, list)
        or not all(isinstance(x, str) and x for x in raw)
        or len(set(raw)) != len(raw)
    ):
        raise ValueError("use unique nonempty strings per catalog")
    return set(raw)


def _integer(x: Any) -> int:
    if type(x) is not int or x < 0:
        raise ValueError("weights and limits must be nonnegative integers")
    return int(x)


def _pairs(rows: Any, left: set[str], right: set[str], size: int) -> Weights:
    if not isinstance(rows, list):
        raise ValueError("expected a list of pairs or score triples")
    pairs = {}
    for row in rows:
        if (
            not isinstance(row, list)
            or len(row) != size
            or any(not isinstance(s, str) for s in row[:2])
        ):
            raise ValueError("invalid candidate")
        a, b = row[:2]
        if a not in left or b not in right or (a, b) in pairs:
            raise ValueError("unknown or duplicate pair")
        pairs[a, b] = _integer(row[-1]) if size == 3 else 1
    return pairs


def groups(w: Weights) -> Iterable[Weights]:
    """Connected components of the positive bipartite graph."""
    links: dict[tuple[int, str], list[Pair]] = defaultdict(list)
    for pair in sorted(w):
        for j in (0, 1):
            links[j, pair[j]].append(pair)
    for start in list(links):
        if start not in links:
            continue
        stack = [start]
        group = {}
        while stack:
            key = stack.pop()
            for pair in links.pop(key, []):
                if pair not in group:
                    group[pair] = w[pair]
                    j = 1 - key[0]
                    stack.append((j, pair[j]))
        yield group


def assign(w: Weights, drop: Optional[Pair] = None) -> tuple[int, set[Pair]]:
    """Rectangular primal-dual assignment. Zero weight cells represent abstention."""
    rows = sorted({a for a, _ in w})
    cols = sorted({b for _, b in w})
    flip = len(rows) > len(cols)
    if flip:
        rows, cols = cols, rows
    n, m = len(rows), len(cols)

    def pair(i: int, j: int) -> Pair:
        a, b = rows[i - 1], cols[j - 1]
        return (b, a) if flip else (a, b)

    costs = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            edge = pair(i, j)
            costs[i][j] = 0 if edge == drop else -w.get(edge, 0)
    u = [0] * (n + 1)
    v = [0] * (m + 1)
    owner = [0] * (m + 1)
    prev = [0] * (m + 1)
    inf = 2 * sum(w.values()) + 1
    for i in range(1, n + 1):
        owner[0] = i
        slack = [inf] * (m + 1)
        used = [False] * (m + 1)
        j = 0
        while True:
            used[j] = True
            r = owner[j]
            delta = inf
            index = 0
            for k in range(1, m + 1):
                if used[k]:
                    continue
                residual = costs[r][k] - u[r] - v[k]
                if residual < slack[k]:
                    slack[k] = residual
                    prev[k] = j
                if slack[k] < delta:
                    delta = slack[k]
                    index = k
            for k in range(m + 1):
                if used[k]:
                    u[owner[k]] += delta
                    v[k] -= delta
                else:
                    slack[k] -= delta
            j = index
            if owner[j] == 0:
                break
        while j:
            last = prev[j]
            owner[j] = owner[last]
            j = last
    choice = {pair(i, j) for j, i in enumerate(owner) if j and i and costs[i][j] < 0}
    return sum(w[e] for e in choice), choice


def _show(edges: Iterable[Pair]) -> list[list[str]]:
    return [list(e) for e in sorted(edges)]


def reconcile(data: dict[str, Any], *, budget: int = 50000000) -> dict[str, Any]:
    """Maximize total positive gain beyond floor with optional explicit hard anchors."""
    _integer(budget)
    if not isinstance(data, dict) or set(data) - {
        "left",
        "right",
        "scores",
        "must",
        "cannot",
        "floor",
        "review",
    }:
        raise ValueError("unexpected fields")
    left = _ids(data.get("left"))
    right = _ids(data.get("right"))
    scores = _pairs(data.get("scores"), left, right, 3)
    anchors = set(_pairs(data.get("must", []), left, right, 2))
    bans = set(_pairs(data.get("cannot", []), left, right, 2))
    floor = _integer(data.get("floor", 0))
    review = _integer(data.get("review", 0))
    if not anchors <= scores.keys() or anchors & bans:
        raise ValueError("missing or forbidden anchor")
    fixed_a = {a for a, _ in anchors}
    fixed_b = {b for _, b in anchors}
    if len(fixed_a) != len(anchors) or len(fixed_b) != len(anchors):
        raise ValueError("anchors are not one to one")
    w = {
        (a, b): s - floor
        for (a, b), s in scores.items()
        if s > floor and a not in fixed_a and b not in fixed_b and (a, b) not in bans
    }
    chosen = set(anchors)
    accepted = set(anchors)
    decisions = []
    components = 0
    work = 0
    objective = 0
    for block in groups(w):
        components += 1
        small, large = sorted([len({e[j] for e in block}) for j in (0, 1)])
        work += small * small * large * (small + 1)
        if work > budget:
            raise ValueError(
                "assignment budget exceeded. Narrow candidate blocks or raise the budget"
            )
        value, selected = assign(block)
        objective += value
        chosen.update(selected)
        for edge in sorted(selected):
            alt, alternative = assign(block, edge)
            margin = value - alt
            if margin > review:
                accepted.add(edge)
            decisions.append(
                dict(
                    pair=list(edge),
                    score=scores[edge],
                    loss=margin,
                    review=margin <= review,
                    remove=_show(selected - alternative),
                    add=_show(alternative - selected),
                )
            )
    return dict(
        gain=objective,
        blocks=components,
        work_bound=work,
        anchors=_show(anchors),
        proposed=_show(chosen),
        accepted=_show(accepted),
        review=_show(chosen - accepted),
        unresolved_left=sorted(left - {a for a, _ in accepted}),
        unresolved_right=sorted(right - {b for _, b in accepted}),
        alternatives=sorted(decisions, key=lambda d: d["pair"]),
    )


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("file", help="JSON candidates and constraints")
    p.add_argument("--budget", type=int, default=50000000)
    p.add_argument(
        "--strict", action="store_true", help="exit 1 if any proposed pair requires review"
    )
    a = p.parse_args(argv)
    try:
        result = reconcile(
            json.loads(Path(a.file).read_text(encoding="utf-8")), budget=a.budget
        )
        print(json.dumps(result, indent=2))
        return int(a.strict and bool(result["review"]))
    except (ValueError, OSError) as exc:
        p.error(str(exc))


def _entry() -> int:
    """Run the sample from source or from the installed wheel, independent of cwd."""
    import sys
    from pathlib import Path

    if sys.argv[1:] != ["--demo"]:
        if sys.argv[1:] in (["--help"], ["-h"]):
            print("Run the bundled example with entitybridge --demo.")
        return main()
    samples = Path(__file__).resolve().parent
    if (
        not (samples / "example.json").is_file()
        or not (samples / "pyproject.toml").is_file()
    ):
        from importlib.metadata import distribution

        dist = distribution("ls787-entitybridge")
        suffix = "share/ls787/entitybridge/example.json"
        match = next((f for f in dist.files or [] if f.as_posix().endswith(suffix)), None)
        if match is None:
            raise SystemExit(
                "Demo data unavailable. Install a wheel or use the source directory."
            )
        samples = Path(str(dist.locate_file(match))).parent
    return main([str(samples / "example.json")])


if __name__ == "__main__":
    raise SystemExit(_entry())
