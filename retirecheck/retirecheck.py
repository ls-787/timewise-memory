"""Review proposed memory edge retirements before applying interval changes to an export."""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from typing import Any, Mapping, Optional, Sequence
from uuid import NAMESPACE_URL, uuid5

STAMP = re.compile(
    r"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})(?:\.([0-9]{1,6}))?(Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
)


def utc(stamp: Any) -> str:
    match = STAMP.fullmatch(stamp) if isinstance(stamp, str) else None
    if match is None or match[3] == "-00:00":
        raise ValueError("expected timestamp with seconds and known UTC offset")
    try:
        text = (
            match[1]
            + "."
            + (match[2] or "").ljust(6, "0")
            + match[3].replace("Z", "+00:00")
        )
        parsed = datetime.fromisoformat(text).astimezone(timezone.utc)
    except (OverflowError, ValueError) as exc:
        raise ValueError("timestamp outside supported calendar") from exc
    return parsed.isoformat(timespec="microseconds").replace("+00:00", "Z")


def ident(v: Any, name: str) -> str:
    if not isinstance(v, str) or not v.strip():
        raise ValueError(f"missing {name}")
    return v


def fingerprint(v: Any) -> str:
    try:
        s = json.dumps(
            v, sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(",", ":")
        )
    except (ValueError, TypeError) as exc:
        raise ValueError("expected finite JSON") from exc
    return hashlib.sha256(s.encode("ascii")).hexdigest()


def parse(data: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(data, Mapping):
        raise ValueError("expected an edge object")
    result = dict(data)
    for k in ("uuid", "group_id", "source_node_uuid", "target_node_uuid", "name"):
        ident(result.get(k), k)
    for k in ("valid_at", "invalid_at", "expired_at"):
        if result.get(k) is not None:
            result[k] = utc(result[k])
        else:
            result[k] = None
    if (
        result["valid_at"]
        and result["invalid_at"]
        and result["invalid_at"] <= result["valid_at"]
    ):
        raise ValueError("invalid edge interval")
    return result


def classify(old: dict[str, Any], new: dict[str, Any], mode: str) -> tuple[str, str]:
    for field in ("group_id", "source_node_uuid", "name"):
        if old[field] != new[field]:
            return "keep", "different_" + field
    if old["target_node_uuid"] == new["target_node_uuid"]:
        return "keep", "same_target"
    if mode == "many":
        return "keep", "multiple_values_allowed"
    if old["valid_at"] is None or new["valid_at"] is None:
        return "review", "unknown_boundary"
    left, right = old["valid_at"], old["invalid_at"]
    start, stop = new["valid_at"], new["invalid_at"]
    if (right and right <= start) or (stop and stop <= left):
        return "keep", "disjoint"
    if old["expired_at"]:
        return "review", "already_expired_overlap"
    if mode == "unknown":
        return "review", "unknown_cardinality"
    if left >= start:
        return "review", "tied_start" if left == start else "later_existing"
    if stop and (not right or right > stop):
        return "split", "temporary_override"
    return "trim", "later_replacement"


def review(request: Mapping[str, Any]) -> dict[str, Any]:
    """Check both the submitted list and the full provided neighborhood for omissions."""
    if not isinstance(request, Mapping) or set(request) != {
        "policy",
        "existing",
        "incoming",
        "proposed",
    }:
        raise ValueError("provide policy, existing, incoming and proposed")
    policy = request["policy"]
    if not isinstance(policy, Mapping) or any(
        not ident(k, "relation") or v not in ("one", "many") for k, v in policy.items()
    ):
        raise ValueError("use one or many for each named relation")
    new = parse(request["incoming"])
    if new["expired_at"] is not None:
        raise ValueError("incoming edge is already expired")
    edges = request["existing"]
    proposed = request["proposed"]
    if not isinstance(edges, list) or not isinstance(proposed, list):
        raise ValueError("expected existing and proposed arrays")
    candidates = {ident(k, "proposed UUID") for k in proposed}
    if len(candidates) != len(proposed):
        raise ValueError("duplicate proposed UUID")
    seen = {new["uuid"]}
    decisions = []
    needed = set()
    ambiguous = []
    tails = set()
    for row in edges:
        old = parse(row)
        uid = old["uuid"]
        if uid in seen:
            raise ValueError("edge UUID repeated")
        seen.add(uid)
        action, reason = classify(old, new, policy.get(new["name"], "unknown"))
        entry: dict[str, Any] = dict(
            uuid=uid, action=action, reason=reason, proposed=uid in candidates
        )
        if action == "review":
            ambiguous.append(uid)
        if action in ("trim", "split"):
            needed.add(uid)
            entry["new_end"] = new["valid_at"]
        if action == "split":
            child = str(
                uuid5(
                    NAMESPACE_URL,
                    fingerprint([uid, new["uuid"], new["invalid_at"], old["invalid_at"]]),
                )
            )
            tails.add(child)
            entry["continuation"] = dict(
                uuid=child, valid_at=new["invalid_at"], invalid_at=old["invalid_at"]
            )
        decisions.append(entry)
    if seen & tails:
        raise ValueError("continuation UUID collision")
    extraneous = sorted(candidates - needed - set(ambiguous))
    omitted = sorted(needed - candidates)
    blocks = []
    if new["valid_at"] is None:
        blocks.append("undated_incoming")
    if ambiguous:
        blocks.append("ambiguous_history")
    if extraneous:
        blocks.append("unexpected_retirements")
    if omitted:
        blocks.append("missing_retirements")
    return dict(
        ready=not blocks,
        reasons=blocks,
        token=fingerprint(request),
        unexpected=extraneous,
        missing=omitted,
        review=sorted(ambiguous),
        decisions=decisions,
    )


def project(request: Mapping[str, Any], token: str) -> dict[str, Any]:
    """Build a new effective-time snapshot. This never connects to or mutates a graph."""
    report = review(request)
    if report["token"] != token:
        raise ValueError("stale review token, recompute against the new export")
    if not report["ready"]:
        raise ValueError("unresolved retirement proposal")
    projected = []
    ancestry = {}
    for item, decision in zip(request["existing"], report["decisions"]):
        head = copy.deepcopy(dict(item))
        if decision["action"] in ("split", "trim"):
            head["invalid_at"] = decision["new_end"]
        projected.append(head)
        if "continuation" in decision:
            tail = copy.deepcopy(dict(item))
            tail.update(decision["continuation"])
            ancestry[tail["uuid"]] = dict(
                parent=item["uuid"], override=request["incoming"]["uuid"]
            )
            projected.append(tail)
    projected.append(copy.deepcopy(request["incoming"]))
    return dict(edges=projected, continuations=ancestry, review_token=token)


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("file", help="JSON proposal or - for stdin")
    p.add_argument(
        "--project",
        metavar="TOKEN",
        help="emit a new effective-time snapshot from a ready review",
    )
    args = p.parse_args(argv)
    try:
        if args.file == "-":
            cfg = json.load(sys.stdin)
        else:
            with open(args.file, encoding="utf-8") as f:
                cfg = json.load(f)
        report = review(cfg) if args.project is None else project(cfg, args.project)
        print(json.dumps(report, indent=2, allow_nan=False))
        return int(report.get("ready", True) is False)
    except (ValueError, OSError) as exc:
        p.error(str(exc))


def _entry() -> int:
    """Run the sample from source or from the installed wheel, independent of cwd."""
    import sys
    from pathlib import Path

    if sys.argv[1:] != ["--demo"]:
        if sys.argv[1:] in (["--help"], ["-h"]):
            print("Run the bundled example with retirecheck --demo.")
        return main()
    samples = Path(__file__).resolve().parent
    if (
        not (samples / "example.json").is_file()
        or not (samples / "pyproject.toml").is_file()
    ):
        from importlib.metadata import distribution

        dist = distribution("ls787-retirecheck")
        suffix = "share/ls787/retirecheck/example.json"
        match = next((f for f in dist.files or [] if f.as_posix().endswith(suffix)), None)
        if match is None:
            raise SystemExit(
                "Demo data unavailable. Install a wheel or use the source directory."
            )
        samples = Path(str(dist.locate_file(match))).parent
    return main([str(samples / "example.json")])


if __name__ == "__main__":
    raise SystemExit(_entry())
