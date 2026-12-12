"""Coalesce memory writes into scoped embedding jobs and resumable index updates."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Callable, Optional, Sequence


def _json(data: Any) -> str:
    _validate(data)
    return json.dumps(
        data, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    )


def _validate(data: Any) -> None:
    if isinstance(data, dict):
        for k, v in data.items():
            if type(k) is not str:
                raise ValueError("need string JSON key")
            _validate(v)
    elif isinstance(data, list):
        for x in data:
            _validate(x)
    elif data is not None and type(data) not in (int, bool, str, float):
        raise ValueError("expected JSON values")


def _hash(data: Any) -> str:
    return hashlib.sha256(_json(data).encode("utf-8")).hexdigest()


def _required(v: Any) -> str:
    if not isinstance(v, str) or not v.strip():
        raise ValueError("expected nonempty strings")
    return v


def _vector(obj: Any, n: int) -> list[float]:
    if not isinstance(obj, list) or len(obj) != n:
        raise ValueError("incorrect embedding dimension")
    if any(type(x) not in (float, int) for x in obj):
        raise ValueError("expected numeric coordinates")
    try:
        vector = [float(x) for x in obj]
    except OverflowError as err:
        raise ValueError("coordinate too large") from err
    if not any(vector) or not all(map(math.isfinite, vector)):
        raise ValueError("expected finite, nonzero vector")
    return vector


class Batch:
    """Plan the final state of an ordered, read-free write window."""

    def __init__(self, data: dict[str, Any]):
        if not isinstance(data, dict) or set(data) != {
            "model",
            "dimension",
            "max_items",
            "max_bytes",
            "writes",
        }:
            raise ValueError("need model, dimension, max_items, max_bytes and writes")
        for k in ("dimension", "max_items", "max_bytes"):
            if type(data[k]) is not int or data[k] < 1:
                raise ValueError("use positive integer limits")
        if not isinstance(data["writes"], list):
            raise ValueError("expected list of writes")
        self.model = _required(data["model"])
        self.dimension: int = data["dimension"]
        self.limit: int = data["max_items"]
        self.bytes: int = data["max_bytes"]
        self._rows: dict[tuple[str, str], dict[str, Any]] = {}
        self._jobs: dict[str, tuple[str, str]] = {}
        seen: dict[tuple[str, str], str] = {}
        self.token = _hash(["writefold-v1", data])
        self.events = len(data["writes"])
        for op in data["writes"]:
            if not isinstance(op, dict) or set(op) != {"scope", "key", "event", "value"}:
                raise ValueError("invalid write")
            scope, key, event = (_required(op[k]) for k in ("scope", "key", "event"))
            value = op["value"]
            if value is not None:
                if not isinstance(value, dict):
                    raise ValueError("value must be a record or null")
                _required(value.get("text"))
            stamp = _hash(op)
            if (scope, event) in seen:
                if seen[scope, event] != stamp:
                    raise ValueError("conflicting event replay")
                continue
            seen[scope, event] = stamp
            history = self._rows.get((scope, key), {}).get("events", [])
            history.append(event)
            self._rows[scope, key] = dict(
                scope=scope,
                key=key,
                events=history,
                value=json.loads(_json(value)),
                job=None,
            )
        self.unique = len(seen)
        for (scope, _key), row in sorted(self._rows.items()):
            if row["value"] is None:
                continue
            text = row["value"]["text"]
            if len(text.encode("utf-8")) > self.bytes:
                raise ValueError("one final text exceeds batch byte limit")
            job = _hash(["writefold-embed-v1", self.model, self.dimension, scope, text])
            row["job"] = job
            self._jobs[job] = (scope, text)

    def _receipts(self, receipts: list[dict[str, Any]]) -> dict[str, list[float]]:
        if not isinstance(receipts, list):
            raise ValueError("expected receipts list")
        ready: dict[str, list[float]] = {}
        for x in receipts:
            if (
                not isinstance(x, dict)
                or set(x) != {"token", "job", "vector"}
                or x["token"] != self.token
            ):
                raise ValueError("wrong receipt or batch")
            job = _required(x["job"])
            if job not in self._jobs:
                raise ValueError("job outside this window")
            vector = _vector(x["vector"], self.dimension)
            if job in ready and ready[job] != vector:
                raise ValueError("conflicting vectors")
            ready[job] = vector
        return ready

    def plan(self, receipts: Optional[list[dict[str, Any]]] = None) -> dict[str, Any]:
        ready = self._receipts([] if receipts is None else receipts)
        chunks: list[dict[str, Any]] = []
        for job, (scope, text) in self._jobs.items():
            if job in ready:
                continue
            size = len(text.encode("utf-8"))
            if (
                not chunks
                or chunks[-1]["scope"] != scope
                or chunks[-1]["bytes"] + size > self.bytes
                or len(chunks[-1]["items"]) == self.limit
            ):
                chunks.append(dict(scope=scope, items=[], bytes=0))
            chunks[-1]["items"].append(dict(job=job, text=text))
            chunks[-1]["bytes"] += size
        puts = sum(r["job"] is not None for r in self._rows.values())
        return dict(
            token=self.token,
            model=self.model,
            dimension=self.dimension,
            counts=dict(
                events=self.events,
                replays=self.events - self.unique,
                overwritten=self.unique - len(self._rows),
                puts=puts,
                deletes=len(self._rows) - puts,
                jobs=len(self._jobs),
                shared=puts - len(self._jobs),
                ready=len(ready),
            ),
            batches=chunks,
        )

    def collect(
        self,
        embed: Callable[[str, list[str]], list[list[float]]],
        receipts: Optional[list[dict[str, Any]]] = None,
        save: Optional[Callable[[dict[str, Any]], None]] = None,
    ) -> list[dict[str, Any]]:
        """Call an ordered embedding function once per pending batch. Check before saving."""
        result = [] if receipts is None else list(receipts)
        for chunk in self.plan(receipts)["batches"]:
            items = chunk["items"]
            vectors = embed(chunk["scope"], [x["text"] for x in items])
            if not isinstance(vectors, list) or len(vectors) != len(items):
                raise ValueError("wrong number of vectors")
            rows = [
                dict(token=self.token, job=it["job"], vector=_vector(v, self.dimension))
                for it, v in zip(items, vectors)
            ]
            for row in rows:
                if save is not None:
                    save(row)
                result.append(row)
        return result

    def materialize(self, receipts: list[dict[str, Any]]) -> list[dict[str, Any]]:
        ready = self._receipts(receipts)
        if len(ready) != len(self._jobs):
            raise ValueError("incomplete embeddings. Resume pending jobs")
        return [
            dict(
                json.loads(_json(row)),
                vector=list(ready[row["job"]]) if row["job"] else None,
            )
            for _, row in sorted(self._rows.items())
        ]

    def waves(self, receipts: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Split final writes so no wave has duplicate indexed text or mixed scopes."""
        layers: dict[tuple[str, int], list[dict[str, Any]]] = {}
        depth: dict[str, int] = {}
        for row in self.materialize(receipts):
            job = row["job"]
            n = depth.get(job, 0) if job else 0
            if job:
                depth[job] = n + 1
            layers.setdefault((row["scope"], n), []).append(row)
        return [
            dict(scope=s, layer=i, rows=rows) for (s, i), rows in sorted(layers.items())
        ]


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("file")
    p.add_argument("--receipts")
    p.add_argument("--output", choices=["plan", "rows", "waves"], default="plan")
    args = p.parse_args(argv)
    try:
        obj = Batch(json.loads(Path(args.file).read_text(encoding="utf-8")))
        receipts = (
            json.loads(Path(args.receipts).read_text(encoding="utf-8"))
            if args.receipts
            else []
        )
        if not isinstance(receipts, list):
            raise ValueError("expected a list of receipts")
        result: Any = (
            obj.plan(receipts)
            if args.output == "plan"
            else obj.materialize(receipts)
            if args.output == "rows"
            else obj.waves(receipts)
        )
        print(json.dumps(result, indent=2, allow_nan=False))
        return 0
    except (ValueError, OSError, RecursionError) as exc:
        p.error(str(exc))


def _entry() -> int:
    """Run the sample from source or from the installed wheel, independent of cwd."""
    import sys
    from pathlib import Path

    if sys.argv[1:] != ["--demo"]:
        if sys.argv[1:] in (["--help"], ["-h"]):
            print("Run the bundled example with writefold --demo.")
        return main()
    samples = Path(__file__).resolve().parent
    if (
        not (samples / "example.json").is_file()
        or not (samples / "pyproject.toml").is_file()
    ):
        from importlib.metadata import distribution

        dist = distribution("ls787-writefold")
        suffix = "share/ls787/writefold/example.json"
        match = next((f for f in dist.files or [] if f.as_posix().endswith(suffix)), None)
        if match is None:
            raise SystemExit(
                "Demo data unavailable. Install a wheel or use the source directory."
            )
        samples = Path(str(dist.locate_file(match))).parent
    return main([str(samples / "example.json")])


if __name__ == "__main__":
    raise SystemExit(_entry())
