"""Measure support and opposition without counting the same memory origin twice."""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional, Sequence


def _name(value: Any) -> str:
    if not isinstance(value, str) or not value.strip() or value.strip() != value:
        raise ValueError("expected nonempty identifier")
    return value


@dataclass(frozen=True)
class Choice:
    mass: int = 0
    low: int = 0
    high: int = 0
    lower_mask: int = 0
    upper_mask: int = 0

    def combine(self, b: Choice) -> Choice:
        return Choice(
            self.mass + b.mass,
            self.low + b.low,
            self.high + b.high,
            self.lower_mask | b.lower_mask,
            self.upper_mask | b.upper_mask,
        )

    def prefer(self, b: Choice) -> Choice:
        if self.mass != b.mass:
            return self if self.mass > b.mass else b
        lo = min((self, b), key=lambda r: (r.low, r.lower_mask))
        hi = min((self, b), key=lambda r: (-r.high, r.upper_mask))
        return Choice(self.mass, lo.low, hi.high, lo.lower_mask, hi.upper_mask)


def _bits(mask: int) -> list[int]:
    result = []
    while mask:
        bit = mask & -mask
        result.append(bit.bit_length() - 1)
        mask ^= bit
    return result


class _Pool:
    """Maximize total evidence weight, then retain both signed extrema on ties."""

    def __init__(self, records: list[dict[str, Any]], budget: int):
        self.budget = budget
        self.names = []
        self.origins: dict[str, int] = {}
        self.lookup = []
        self.single = []
        self.raw = 0
        for i, r in enumerate(records):
            ids = r.get("sources")
            weight = r.get("weight")
            if (
                set(r) != {"id", "sources", "weight", "stance"}
                or not isinstance(ids, list)
                or not ids
            ):
                raise ValueError("each item needs id, stance, weight and nonempty sources")
            checked = [_name(k) for k in ids]
            if len(set(checked)) != len(ids):
                raise ValueError("duplicate source on item")
            if (
                type(weight) is not int
                or weight <= 0
                or r["stance"] not in ("for", "against")
            ):
                raise ValueError("expected positive integer weight and for or against")
            self.names.append(_name(r["id"]))
            self.lookup.append(sorted(checked))
            for key in checked:
                self.origins[key] = self.origins.get(key, 0) | (1 << i)
            signed = weight if r["stance"] == "for" else -weight
            self.raw += signed
            self.single.append(Choice(weight, signed, signed, 1 << i, 1 << i))
        if len(set(self.names)) != len(records):
            raise ValueError("duplicate evidence ID")
        self.all = (1 << len(records)) - 1
        self.conflicts = []
        for keys in self.lookup:
            mask = 0
            for k in keys:
                mask |= self.origins[k]
            self.conflicts.append(mask)
        self.cache = {0: Choice()}

    def components(self, bits: int) -> list[int]:
        result = []
        while bits:
            seen = 0
            todo = bits & -bits
            while todo:
                bit = todo & -todo
                seen |= bit
                todo = (todo | self.conflicts[bit.bit_length() - 1]) & bits & ~seen
            bits ^= seen
            result.append(seen)
        return result

    def solve(self, start: int) -> Choice:
        # Explicit postorder traversal avoids recursion depth depending on input.
        stack = [start]
        while stack:
            mask = stack[-1]
            if mask in self.cache:
                stack.pop()
                continue
            if len(self.cache) + len(stack) > self.budget:
                raise ValueError(
                    "state budget exceeded. Narrow the claim or increase --budget"
                )
            groups = self.components(mask)
            if len(groups) > 1:
                missing = [g for g in groups if g not in self.cache]
                if missing:
                    stack.extend(reversed(missing))
                    continue
                value = Choice()
                for part in groups:
                    value = value.combine(self.cache[part])
                self.cache[mask] = value
                continue
            # Branch on the most contested origin. Use none or exactly one of its items.
            counts: dict[str, int] = {}
            for i in _bits(mask):
                for source in self.lookup[i]:
                    counts[source] = counts.get(source, 0) + 1
            origin = max(counts, key=lambda k: counts[k])
            contenders = mask & self.origins[origin]
            rest = mask ^ contenders
            if rest not in self.cache:
                stack.append(rest)
                continue
            value = self.cache[rest]
            for i in _bits(contenders):
                sub = mask & ~self.conflicts[i]
                if sub not in self.cache:
                    stack.append(sub)
                    break
                value = value.prefer(self.single[i].combine(self.cache[sub]))
            else:
                self.cache[mask] = value
        return self.cache[start]

    def report(self, result: Choice, threshold: int) -> dict[str, Any]:
        state = (
            "for"
            if result.low >= threshold
            else "against"
            if result.high <= -threshold
            else "review"
        )
        return dict(
            weight=result.mass,
            minimum=result.low,
            maximum=result.high,
            status=state,
            lower=[self.names[i] for i in _bits(result.lower_mask)],
            upper=[self.names[i] for i in _bits(result.upper_mask)],
        )


def analyze(
    data: dict[str, Any], *, without_each: bool = False, budget: int = 50000
) -> dict[str, Any]:
    """Analyze one claim under a specified provenance and weight policy."""
    if not isinstance(data, dict) or set(data) - {"claim", "evidence", "threshold"}:
        raise ValueError("invalid claim fields")
    claim = _name(data.get("claim"))
    threshold = data.get("threshold", 1)
    if type(threshold) is not int or threshold < 1 or type(budget) is not int or budget < 1:
        raise ValueError("threshold and state budget must be positive integers")
    items = data.get("evidence")
    if not isinstance(items, list) or not all(isinstance(r, dict) for r in items):
        raise ValueError("expected evidence list")
    pool = _Pool(sorted(items, key=lambda r: _name(r.get("id"))), budget)
    pick = pool.report(pool.solve(pool.all), threshold)
    leaving = {}
    sensitive = []
    if without_each:
        for source, mask in sorted(pool.origins.items()):
            alt = pool.report(pool.solve(pool.all & ~mask), threshold)
            leaving[source] = alt
            if alt["status"] != pick["status"]:
                sensitive.append(source)
    return dict(
        claim=claim,
        threshold=threshold,
        items=len(items),
        sources=len(pool.origins),
        naive_net=pool.raw,
        blocks=len(pool.components(pool.all)),
        decision=pick,
        without=leaving if without_each else None,
        sensitive=sensitive if without_each else None,
        states=len(pool.cache),
    )


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("file")
    p.add_argument("--without-each", action="store_true")
    p.add_argument(
        "--strict",
        action="store_true",
        help="exit 1 for ambiguous or tested unstable outcomes",
    )
    p.add_argument("--budget", type=int, default=50000)
    a = p.parse_args(argv)
    try:
        result = analyze(
            json.loads(Path(a.file).read_text(encoding="utf-8")),
            without_each=a.without_each,
            budget=a.budget,
        )
        print(json.dumps(result, indent=2))
        return int(
            a.strict
            and bool(result["decision"]["status"] == "review" or result["sensitive"])
        )
    except (ValueError, OSError) as exc:
        p.error(str(exc))


def _entry() -> int:
    """Run the sample from source or from the installed wheel, independent of cwd."""
    import sys
    from pathlib import Path

    if sys.argv[1:] != ["--demo"]:
        if sys.argv[1:] in (["--help"], ["-h"]):
            print("Run the bundled example with claimbalance --demo.")
        return main()
    samples = Path(__file__).resolve().parent
    if (
        not (samples / "example.json").is_file()
        or not (samples / "pyproject.toml").is_file()
    ):
        from importlib.metadata import distribution

        dist = distribution("ls787-claimbalance")
        suffix = "share/ls787/claimbalance/example.json"
        match = next((f for f in dist.files or [] if f.as_posix().endswith(suffix)), None)
        if match is None:
            raise SystemExit(
                "Demo data unavailable. Install a wheel or use the source directory."
            )
        samples = Path(str(dist.locate_file(match))).parent
    return main([str(samples / "example.json"), "--without-each"])


if __name__ == "__main__":
    raise SystemExit(_entry())
