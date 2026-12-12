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


def line_control(folder, base, left, right):
    for name, item in [("base", base), ("left", left), ("right", right)]:
        (folder / name).write_text(
            "" if item is None else json.dumps(item, sort_keys=True) + "\n"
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
    assert first == second == base
    if left is None:
        store.delete(ns, key)
    else:
        store.put(ns, key, left)
    store.put(ns, key, right)
    return store.get(ns, key).value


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
                        structured_conflicts=0,
                        whole_put_loses_update=None if expected_conflict else 0,
                    ),
                )
                stats["cases"] += 1
                app = stale(store, f"{name}/{i}", base, left, right)
                if not expected_conflict:
                    stats["whole_put_loses_update"] += int(app != expected)
                g = line_control(Path(folder), base, left, right)
                if g is None:
                    stats["git_conflicts"] += 1
                else:
                    assert g == expected
                cfg = dict(
                    base=state(base),
                    left=state(left),
                    right=state(right),
                    sets=["/sources"],
                    atomic=["/interval"],
                )
                report = merge(cfg)
                assert report["clean"] != expected_conflict
                if report["clean"]:
                    assert report["snapshot"] == state(expected)
                else:
                    stats["structured_conflicts"] += 1
                    assert report["snapshot"] is None
                    q = merge(
                        cfg,
                        dict(
                            token=report["token"],
                            choices={x["path"]: "right" for x in report["conflicts"]},
                        ),
                    )
                    assert q["snapshot"] == state(right)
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
