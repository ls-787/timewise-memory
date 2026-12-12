"""Plan the impact of forgetting source memories and check reconstruction receipts offline."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import defaultdict, deque
from typing import Any, Mapping, Optional, Sequence


def text(v: Any, label: str) -> str:
    if not isinstance(v, str) or not v.strip():
        raise ValueError(f"missing {label}")
    return v


def names(items: Any, what: str) -> list[str]:
    if not isinstance(items, list) or not items:
        raise ValueError(f"nonempty list required for {what}")
    values = [text(v, what) for v in items]
    if len(set(values)) != len(values):
        raise ValueError(f"duplicate in {what}")
    return sorted(values)


def parse(data: Mapping[str, Any]) -> tuple[dict[str, dict[str, Any]], list[str]]:
    if not isinstance(data, Mapping) or set(data) != {"scope", "nodes", "forget"}:
        raise ValueError("supply scope, nodes and forget")
    text(data["scope"], "scope")
    raw = data["nodes"]
    if not isinstance(raw, list):
        raise ValueError("expected nodes list")
    nodes = {}
    for item in raw:
        if not isinstance(item, Mapping) or set(item) - {"id", "store", "rev", "recipes"}:
            raise ValueError("unknown node fields")
        key = text(item.get("id"), "id")
        if key in nodes:
            raise ValueError("duplicate id")
        options = []
        if "recipes" in item:
            opts = item["recipes"]
            if not isinstance(opts, list) or not opts:
                raise ValueError("a derived node requires one or more recipes")
            for recipe in opts:
                options.append(names(recipe, "parents"))
        nodes[key] = dict(
            id=key,
            store=text(item.get("store"), "store"),
            rev=text(item.get("rev"), "rev"),
            recipes=sorted(options),
        )
    for item in nodes.values():
        for recipe in item["recipes"]:
            if any(k not in nodes for k in recipe):
                raise ValueError(f"unknown parent for {item['id']}")
    forget = names(data["forget"], "forget")
    if any(key not in nodes or nodes[key]["recipes"] for key in forget):
        raise ValueError("forget must name source nodes")
    return nodes, forget


def plan(data: Mapping[str, Any]) -> dict[str, Any]:
    """Compute influence paths, then solve remaining support from grounded sources only."""
    nodes, forget = parse(data)
    indexed: dict[str, list[tuple[str, int]]] = defaultdict(list)
    sources = []
    sizes = {}
    for key in sorted(nodes):
        opts = nodes[key]["recipes"]
        if not opts:
            sources.append(key)
        for i, option in enumerate(opts):
            sizes[key, i] = len(option)
            for parent in option:
                indexed[parent].append((key, i))

    def derive(roots: list[str]) -> dict[str, list[str]]:
        queue = deque(roots)
        ready: dict[str, list[str]] = {k: [] for k in roots}
        pending = sizes.copy()
        while queue:
            for child, j in indexed[queue.popleft()]:
                if child in ready:
                    continue
                pending[child, j] -= 1
                if not pending[child, j]:
                    ready[child] = nodes[child]["recipes"][j]
                    queue.append(child)
        return ready

    if len(derive(sources)) != len(nodes):
        raise ValueError("history contains nodes without a grounded derivation")
    from_parent: dict[str, Optional[str]] = {k: None for k in forget}
    root = {k: k for k in forget}
    search = deque(forget)
    while search:
        parent = search.popleft()
        for child, _ in indexed[parent]:
            if child not in from_parent:
                from_parent[child] = parent
                root[child] = root[parent]
                search.append(child)
    available = derive([k for k in sources if k not in from_parent])
    dead = sorted(set(from_parent) - set(available))
    rebuild = [k for k in available if k in from_parent]
    work = []
    for key in dead + rebuild:
        item = nodes[key]
        work.append(
            dict(
                id=key,
                store=item["store"],
                old=item["rev"],
                action="rebuild" if key in available else "remove",
                inputs=available.get(key, []),
                from_parent=from_parent[key],
                root=root[key],
            )
        )
    bound = dict(scope=data["scope"], nodes=nodes, forget=forget, work=work)
    token = hashlib.sha256(
        json.dumps(bound, sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode(
            "ascii"
        )
    ).hexdigest()
    return dict(
        scope=data["scope"],
        token=token,
        summary=dict(
            nodes=len(nodes),
            unaffected=len(nodes) - len(work),
            quarantine=len(work),
            remove=len(dead),
            rebuild=len(rebuild),
        ),
        quarantine=sorted(from_parent),
        work=work,
    )


def explain(report: Mapping[str, Any], node: str) -> list[str]:
    """Reconstruct one shortest path from a forgotten source to an affected node."""
    prev = {r["id"]: r["from_parent"] for r in report["work"]}
    if node not in prev:
        raise ValueError("node is outside the affected set")
    path: list[str] = []
    while node is not None:
        if node not in prev or len(path) >= len(prev):
            raise ValueError("invalid influence chain")
        path.append(node)
        node = prev[node]
    return path[::-1]


def verify(data: Mapping[str, Any], bundle: Mapping[str, Any]) -> dict[str, Any]:
    """Check exact planned work and parent revisions. This cannot inspect stored bytes."""
    expected = plan(data)
    nodes, _ = parse(data)
    if (
        not isinstance(bundle, Mapping)
        or set(bundle) != {"token", "results"}
        or bundle["token"] != expected["token"]
    ):
        raise ValueError("stale or malformed receipt bundle")
    if not isinstance(bundle["results"], list):
        raise ValueError("results must be a list")
    receipts = {}
    tasks = {t["id"]: t for t in expected["work"]}
    for r in bundle["results"]:
        if not isinstance(r, Mapping):
            raise ValueError("expected receipt object")
        key = text(r.get("id"), "receipt id")
        if key in receipts or key not in tasks:
            raise ValueError("duplicate or out-of-plan receipt")
        receipts[key] = r
    versions = {k: v["rev"] for k, v in nodes.items() if k not in tasks}
    problems = []
    for key, action in tasks.items():
        r = receipts.get(key)
        problem = None
        if r is None:
            problem = "missing"
        elif r.get("old") != action["old"] or r.get("action") != action["action"]:
            problem = "stale_operation"
        elif action["action"] == "remove":
            if set(r) != {"id", "old", "action"}:
                problem = "invalid_removal"
        elif (
            set(r) != {"id", "old", "action", "new", "inputs"}
            or not isinstance(r.get("new"), str)
            or not r["new"].strip()
            or r["new"] == r["old"]
        ):
            problem = "missing_new_revision"
        elif any(k not in versions for k in action["inputs"]):
            problem = "unverified_dependency"
        elif r["inputs"] != {k: versions[k] for k in action["inputs"]}:
            problem = "wrong_inputs"
        else:
            versions[key] = r["new"]
        if problem:
            problems.append(dict(id=key, reason=problem))
    return dict(
        consistent=not problems,
        expected=len(tasks),
        received=len(receipts),
        problems=problems,
    )


def read(path: str) -> Any:
    def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise ValueError("duplicate JSON key in graph or receipt")
        return fields

    with open(path, encoding="utf-8") as f:
        return json.load(f, object_pairs_hook=unique)


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("file", help="scope and provenance JSON")
    group = p.add_mutually_exclusive_group()
    group.add_argument("--why", help="trace an affected ID back to one forgotten source")
    group.add_argument("--verify", help="check receipt JSON against the original export")
    args = p.parse_args(argv)
    try:
        data = read(args.file)
        report = verify(data, read(args.verify)) if args.verify else plan(data)
        if args.why:
            report = dict(path=explain(report, args.why))
        print(json.dumps(report, indent=2, allow_nan=False))
        return int(report.get("consistent", True) is False)
    except (ValueError, OSError) as exc:
        p.error(str(exc))


def _entry() -> int:
    """Run the sample from source or from the installed wheel, independent of cwd."""
    import sys
    from pathlib import Path

    if sys.argv[1:] != ["--demo"]:
        if sys.argv[1:] in (["--help"], ["-h"]):
            print("Run the bundled example with forgetplan --demo.")
        return main()
    samples = Path(__file__).resolve().parent
    if (
        not (samples / "example.json").is_file()
        or not (samples / "pyproject.toml").is_file()
    ):
        from importlib.metadata import distribution

        dist = distribution("ls787-forgetplan")
        suffix = "share/ls787/forgetplan/example.json"
        match = next((f for f in dist.files or [] if f.as_posix().endswith(suffix)), None)
        if match is None:
            raise SystemExit(
                "Demo data unavailable. Install a wheel or use the source directory."
            )
        samples = Path(str(dist.locate_file(match))).parent
    return main([str(samples / "example.json"), "--why", "profile-vector"])


if __name__ == "__main__":
    raise SystemExit(_entry())
