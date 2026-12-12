"""Three-way reconciliation for scoped fact snapshots with explicit conflict resolution."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from typing import Any, Mapping, Optional, Sequence

ABSENT = object()
VERSIONS = ("base", "left", "right")


def canonical(x: Any) -> str:
    try:
        return json.dumps(
            x, sort_keys=True, allow_nan=False, ensure_ascii=True, separators=(",", ":")
        )
    except (TypeError, ValueError) as exc:
        raise ValueError("expected finite JSON") from exc


def eq(a: Any, b: Any) -> bool:
    if a is ABSENT or b is ABSENT:
        return a is b
    return canonical(a) == canonical(b)


def escape(k: str) -> str:
    return k.replace("~", "~0").replace("/", "~1")


def pointers(values: Any) -> set[str]:
    if not isinstance(values, list) or any(
        not isinstance(p, str) or not p.startswith("/") or re.search(r"~(?![01])", p)
        for p in values
    ):
        raise ValueError("expected an array of JSON pointers relative to one fact")
    if len(set(values)) != len(values):
        raise ValueError("duplicate policy pointer")
    return set(values)


def normalize(obj: Any, path: str, sets: set[str], depth: int = 0) -> Any:
    if depth > 64:
        raise ValueError("fact nesting exceeds 64 levels")
    if path in sets:
        if not isinstance(obj, list) or any(not isinstance(v, str) for v in obj):
            raise ValueError(f"{path} requires a list of strings")
        return sorted(set(obj))
    if isinstance(obj, dict):
        if not all(isinstance(k, str) for k in obj):
            raise ValueError("JSON object keys must be strings")
        return {
            k: normalize(v, path + "/" + escape(k), sets, depth + 1)
            for k, v in sorted(obj.items())
        }
    if isinstance(obj, list):
        return [
            normalize(v, path + "/" + str(i), set(), depth + 1) for i, v in enumerate(obj)
        ]
    if obj is not None and type(obj) not in (str, bool, int, float):
        raise ValueError("non-JSON value")
    canonical(obj)
    return obj


def document(request: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(request, Mapping) or set(request) - {
        "base",
        "left",
        "right",
        "atomic",
        "sets",
    }:
        raise ValueError("unknown merge fields")
    atomic, sets = pointers(request.get("atomic", [])), pointers(request.get("sets", []))
    rules = atomic | sets
    if atomic & sets or any(a.startswith(b + "/") for a in rules for b in rules):
        raise ValueError("overlapping policy paths")
    states = {}
    scopes = set()
    for label in VERSIONS:
        state = request.get(label)
        if not isinstance(state, Mapping) or set(state) != {"scope", "facts"}:
            raise ValueError(f"invalid {label} snapshot")
        scope, facts = state["scope"], state["facts"]
        if not isinstance(scope, str) or not scope.strip() or not isinstance(facts, dict):
            raise ValueError("invalid scope or facts")
        scopes.add(scope)
        clean = {}
        for key, value in facts.items():
            if not isinstance(key, str) or not key.strip() or not isinstance(value, dict):
                raise ValueError("each fact needs a string ID and an object")
            clean[key] = normalize(value, "", sets)
        states[label] = clean
    if len(scopes) != 1:
        raise ValueError("cannot merge different scopes")
    return dict(scope=scopes.pop(), states=states, atomic=sorted(atomic), sets=sorted(sets))


def merge(
    request: Mapping[str, Any],
    resolution: Optional[Mapping[str, Any]] = None,
    *,
    redact: bool = False,
) -> dict[str, Any]:
    """Return a full snapshot or unresolved conflicts. Never emit a partial snapshot."""
    doc = document(request)
    ticket = hashlib.sha256(canonical(doc).encode("ascii")).hexdigest()
    choices: Mapping[str, Any] = {}
    if resolution is not None:
        if (
            not isinstance(resolution, Mapping)
            or set(resolution) != {"token", "choices"}
            or resolution.get("token") != ticket
        ):
            raise ValueError("resolution token does not match the inputs")
        choices = resolution["choices"]
        if not isinstance(choices, Mapping) or any(
            v not in VERSIONS for v in choices.values()
        ):
            raise ValueError("select base, left or right for each conflict")
    atomic, sets = set(doc["atomic"]), set(doc["sets"])
    conflicts = []
    decisions: list[dict[str, str]] = []
    seen = set()

    def reconcile(path: str, relative: str, a: Any, b: Any, c: Any) -> Any:
        if eq(a, b) and eq(a, c):
            return a
        if eq(b, c):
            decisions.append(dict(path=path, rule="agree"))
            return b
        if eq(a, b):
            decisions.append(dict(path=path, rule="right"))
            return c
        if eq(a, c):
            decisions.append(dict(path=path, rule="left"))
            return b
        if relative in sets and b is not ABSENT and c is not ABSENT:
            initial = set() if a is ABSENT else set(a)
            left, right = set(b), set(c)
            decisions.append(dict(path=path, rule="set_membership"))
            return sorted((left & right) | ((left | right) - initial))
        if (
            relative not in atomic
            and isinstance(a, dict)
            and isinstance(b, dict)
            and isinstance(c, dict)
        ):
            out = {}
            for field in sorted(set(a) | set(b) | set(c)):
                suffix = "/" + escape(field)
                val = reconcile(
                    path + suffix,
                    relative + suffix,
                    a.get(field, ABSENT),
                    b.get(field, ABSENT),
                    c.get(field, ABSENT),
                )
                if val is not ABSENT:
                    out[field] = val
            return out
        seen.add(path)
        if path in choices:
            chosen = choices[path]
            decisions.append(dict(path=path, rule="resolved_" + chosen))
            return {"base": a, "left": b, "right": c}[chosen]
        reason = (
            "delete_edit"
            if b is ABSENT or c is ABSENT
            else (
                "add_add"
                if a is ABSENT
                else ("atomic" if relative in atomic else "edit_edit")
            )
        )
        item: dict[str, Any] = dict(path=path, reason=reason)
        if not redact:
            for label, value in zip(VERSIONS, (a, b, c)):
                item[label] = (
                    dict(present=False)
                    if value is ABSENT
                    else dict(present=True, value=value)
                )
        conflicts.append(item)
        return ABSENT

    docs = [doc["states"][label] for label in VERSIONS]
    merged = {}
    for key in sorted(set().union(*docs)):
        data = reconcile("/facts/" + escape(key), "", *(d.get(key, ABSENT) for d in docs))
        if data is not ABSENT:
            merged[key] = data
    if set(choices) - seen:
        raise ValueError("resolution contains a path with no conflict")
    snapshot = None if conflicts or redact else dict(scope=doc["scope"], facts=merged)
    return dict(
        token=ticket,
        clean=not conflicts,
        conflicts=conflicts,
        decisions=decisions,
        snapshot=snapshot,
    )


def load(path: str) -> Any:
    def unique(items: list[tuple[str, Any]]) -> dict[str, Any]:
        obj = dict(items)
        if len(obj) != len(items):
            raise ValueError("duplicate JSON keys")
        return obj

    with open(path, encoding="utf-8") as f:
        return json.load(f, object_pairs_hook=unique)


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("request", help="file containing three scoped snapshots")
    p.add_argument("--resolve", help="review token and path choices as JSON")
    p.add_argument(
        "--redact",
        action="store_true",
        help="omit values and snapshot while retaining paths",
    )
    a = p.parse_args(argv)
    try:
        report = merge(
            load(a.request), load(a.resolve) if a.resolve else None, redact=a.redact
        )
        print(json.dumps(report, indent=2, allow_nan=False))
        return int(not report["clean"])
    except (OSError, ValueError, RecursionError) as exc:
        p.error(str(exc))


def _entry() -> int:
    """Run the sample from source or from the installed wheel, independent of cwd."""
    import sys
    from pathlib import Path

    if sys.argv[1:] != ["--demo"]:
        if sys.argv[1:] in (["--help"], ["-h"]):
            print("Run the bundled example with memorypatch --demo.")
        return main()
    samples = Path(__file__).resolve().parent
    if (
        not (samples / "example.json").is_file()
        or not (samples / "pyproject.toml").is_file()
    ):
        from importlib.metadata import distribution

        dist = distribution("ls787-memorypatch")
        suffix = "share/ls787/memorypatch/example.json"
        match = next((f for f in dist.files or [] if f.as_posix().endswith(suffix)), None)
        if match is None:
            raise SystemExit(
                "Demo data unavailable. Install a wheel or use the source directory."
            )
        samples = Path(str(dist.locate_file(match))).parent
    return main([str(samples / "example.json")])


if __name__ == "__main__":
    raise SystemExit(_entry())
