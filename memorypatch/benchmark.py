"""Compare structured merges, line-oriented Git and stale whole-document writes."""

import argparse
import copy
import json
import subprocess
import tempfile
from pathlib import Path

from langgraph.store.memory import InMemoryStore

from memorypatch import merge


def cases(i):
    base = dict(
        desk=f"B{i}",
        language=("en", "es", "de")[i % 3],
        metadata={"channel": ("email", "chat", "phone", "print")[i % 4], "priority": i % 6},
        sources=["note"],
        interval=dict(start=3, stop=10),
    )
    desk = dict(base, desk=f"C{i}")
    other = dict(base, desk=f"D{i}")
    lang = dict(base, language="fr")
    yield "one_sided", base, desk, base, desk
    yield "identical", base, desk, desk, desk
    yield "disjoint", base, desk, lang, dict(desk, language="fr")
    yield (
        "sources",
        base,
        dict(base, sources=["a", "note"]),
        dict(base, sources=["b", "note"]),
        dict(base, sources=["a", "b", "note"]),
    )
    yield "same_field", base, desk, other, None
    yield "delete_edit", base, None, desk, None
    yield (
        "coupled",
        base,
        dict(base, interval=dict(start=8, stop=10)),
        dict(base, interval=dict(start=3, stop=6)),
        None,
    )


def line_control(folder, base, left, right, indent=None):
    for name, item in [("base", base), ("left", left), ("right", right)]:
        (folder / name).write_text(
            "" if item is None else json.dumps(item, sort_keys=True, indent=indent) + "\n"
        )
    proc = subprocess.run(
        ["git", "merge-file", "--diff3", "-p", "left", "base", "right"],
        capture_output=True,
        text=True,
        cwd=folder,
        check=False,
    )
    if proc.returncode not in (0, 1):
        raise RuntimeError(proc.stderr)
    return None if proc.returncode else json.loads(proc.stdout)


def stale(store, key, base, left, right):
    ns = ("bench", "facts")
    store.put(ns, key, copy.deepcopy(base))
    first = store.get(ns, key).value
    second = store.get(ns, key).value
    if not (first == second == base):
        raise AssertionError("Reference check failed for first == second == base")
    if left is None:
        store.delete(ns, key)
    else:
        store.put(ns, key, left)
    store.put(ns, key, right)
    return store.get(ns, key).value


def fields(original, left, right):
    """Dictionary recursion with scalar/list equality. Covers the fixed fixture schema."""
    if left == right or right == original:
        return False, left
    if left == original:
        return False, right
    if not all(isinstance(obj, dict) for obj in (original, left, right)):
        return True, None
    if original.keys() != left.keys() or original.keys() != right.keys():
        raise ValueError("control expects a fixed schema")
    out = {}
    for k in original:
        blocked, value = fields(original[k], left[k], right[k])
        if blocked:
            return True, None
        out[k] = value
    return False, out


def state(doc):
    return dict(scope="bench", facts={} if doc is None else {"actor": doc})


def run():
    results = {}
    store = InMemoryStore()
    with tempfile.TemporaryDirectory() as folder:
        for i in range(24):
            for name, base, left, right, expected in cases(i):
                expected_conflict = expected is None
                stats = results.setdefault(
                    name,
                    dict(
                        cases=0,
                        requires_review=expected_conflict,
                        git_conflicts=0,
                        git_indented_conflicts=0,
                        field_conflicts=0,
                        field_inverted_intervals=0,
                        structured_conflicts=0,
                        whole_put_loses_update=None if expected_conflict else 0,
                    ),
                )
                stats["cases"] += 1
                app = stale(store, f"{name}/{i}", base, left, right)
                if not expected_conflict:
                    stats["whole_put_loses_update"] += int(app != expected)
                for indent, metric in (
                    (None, "git_conflicts"),
                    (2, "git_indented_conflicts"),
                ):
                    g = line_control(Path(folder), base, left, right, indent)
                    if g is None:
                        stats[metric] += 1
                    elif g != expected:
                        raise RuntimeError(f"unexpected unconflicted merge for {name}")
                conflict, simple = fields(base, left, right)
                stats["field_conflicts"] += int(conflict)
                if not conflict:
                    interval = simple["interval"]
                    stats["field_inverted_intervals"] += int(
                        interval["start"] >= interval["stop"]
                    )
                    if name != "coupled" and simple != expected:
                        raise RuntimeError("incorrect independent field control")
                cfg = dict(
                    base=state(base),
                    left=state(left),
                    right=state(right),
                    sets=["/sources"],
                    atomic=["/interval"],
                )
                report = merge(cfg)
                if not (report["clean"] != expected_conflict):
                    raise AssertionError(
                        "Reference check failed for report['clean'] != expected_conflict"
                    )
                if report["clean"]:
                    if not (report["snapshot"] == state(expected)):
                        raise AssertionError(
                            "Reference check failed for report['snapshot'] == state(expected)"
                        )
                else:
                    stats["structured_conflicts"] += 1
                    if not (report["snapshot"] is None):
                        raise AssertionError(
                            "Reference check failed for report['snapshot'] is None"
                        )
                    q = merge(
                        cfg,
                        dict(
                            token=report["token"],
                            choices={x["path"]: "right" for x in report["conflicts"]},
                        ),
                    )
                    if not (q["snapshot"] == state(right)):
                        raise AssertionError(
                            "Reference check failed for q['snapshot'] == state(right)"
                        )
    return results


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
