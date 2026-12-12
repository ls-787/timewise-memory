"""Compile a Qdrant visibility filter and audit memory retrieval against ranked metadata."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from typing import Any, Mapping, Optional, Sequence

MAX_TIME = 2**53 - 1
VERSION = "retrievallane-v1"
DENY_MARKER = "_present"


def name(v: Any, field: str, star: bool = False) -> str:
    if (
        not isinstance(v, str)
        or not v
        or v != v.strip()
        or "\x00" in v
        or (v == "*" and not star)
    ):
        raise ValueError(f"invalid {field}")
    return v


def tick(v: Any) -> int:
    if type(v) is not int or not 0 <= v <= MAX_TIME:
        raise ValueError("use nonnegative integer times <= 2^53-1")
    return int(v)


def audience(v: Any) -> list[str]:
    if not isinstance(v, list):
        raise ValueError("audience must be a list")
    for entry in v:
        member = name(entry, "audience")
        if member != "all":
            category, _, key = member.partition(":")
            if category not in ("user", "team") or not name(key, "principal"):
                raise ValueError("invalid principal")
    return sorted(set(v))


def context(raw: Mapping[str, Any]) -> dict[str, Any]:
    fields = ("tenant", "project", "user", "agent", "session")
    if not isinstance(raw, Mapping) or set(raw) != {*fields, "teams", "at"}:
        raise ValueError("invalid request fields")
    teams = raw["teams"]
    if not isinstance(teams, list):
        raise ValueError("supply teams as a list")
    at = tick(raw["at"])
    if at == MAX_TIME:
        raise ValueError("reserved end-of-time sentinel")
    return {
        **{k: name(raw[k], k) for k in fields},
        "teams": sorted({name(v, "team") for v in teams}),
        "at": at,
    }


def payload(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Validate metadata before indexing. Do not include text in this audit payload."""
    fields = ("tenant", "project", "agent", "session")
    if not isinstance(raw, Mapping) or set(raw) != {
        *fields,
        "id",
        "allow",
        "deny",
        "since",
        "until",
        "live",
    }:
        raise ValueError("invalid metadata shape")
    start = tick(raw["since"])
    end = MAX_TIME if raw["until"] is None else tick(raw["until"])
    if start >= end or type(raw["live"]) is not bool:
        raise ValueError("invalid interval or live flag")
    return dict(
        version=VERSION,
        id=name(raw["id"], "id"),
        **{k: name(raw[k], k, k in ("session", "agent")) for k in fields},
        allow=audience(raw["allow"]),
        deny=[DENY_MARKER, *audience(raw["deny"])],
        since=start,
        until=end,
        live=raw["live"],
    )


def principals(c: Mapping[str, Any]) -> list[str]:
    return ["all", "user:" + c["user"], *["team:" + v for v in c["teams"]]]


def qdrant_filter(request: Mapping[str, Any]) -> dict[str, Any]:
    """Build a JSON-compatible Qdrant filter for validated flat payloads."""
    c = context(request)
    members = principals(c)
    must: list[dict[str, Any]] = [
        {"key": k, "match": {"value": v}}
        for k, v in (
            ("version", VERSION),
            ("deny", DENY_MARKER),
            ("tenant", c["tenant"]),
            ("project", c["project"]),
            ("live", True),
        )
    ]
    for k in ("agent", "session"):
        must.append({"key": k, "match": {"any": ["*", c[k]]}})
    must.extend(
        [
            {"key": "since", "range": {"lte": c["at"]}},
            {"key": "until", "range": {"gt": c["at"]}},
            {"key": "allow", "match": {"any": members}},
        ]
    )
    return {"must": must, "must_not": [{"key": "deny", "match": {"any": members}}]}


def reasons(c: Mapping[str, Any], p: Mapping[str, Any]) -> list[str]:
    errors = []
    for field in ("tenant", "project"):
        if c[field] != p[field]:
            errors.append(field)
    for field in ("agent", "session"):
        if p[field] not in (c[field], "*"):
            errors.append(field)
    if not p["live"]:
        errors.append("inactive")
    if c["at"] < p["since"]:
        errors.append("future")
    if c["at"] >= p["until"]:
        errors.append("expired")
    identities = set(principals(c))
    if not identities.intersection(p["allow"]):
        errors.append("not_granted")
    if identities.intersection(p["deny"]):
        errors.append("denied")
    return errors


def audit(data: Mapping[str, Any]) -> dict[str, Any]:
    """Compute the visible top-k and diagnose filtering after an unfiltered cutoff."""
    if not isinstance(data, Mapping) or set(data) - {
        "request",
        "ranked",
        "k",
        "depth",
        "returned",
    }:
        raise ValueError("unexpected audit fields")
    c = context(data.get("request", {}))
    k = tick(data.get("k"))
    depth = tick(data.get("depth", k))
    ranked = data.get("ranked")
    if not k or not isinstance(ranked, list):
        raise ValueError("need positive k and ranked metadata")
    findings: dict[str, list[str]] = {}
    eligible = []
    counts: Counter[str] = Counter()
    required: Optional[int] = None
    prefix = []
    for rank, raw in enumerate(ranked, 1):
        p = payload(raw)
        key = p["id"]
        if key in findings:
            raise ValueError("duplicate candidate")
        blocked = reasons(c, p)
        findings[key] = blocked
        counts.update(blocked)
        if not blocked:
            eligible.append(key)
            if rank <= depth:
                prefix.append(key)
            if len(eligible) == k:
                required = rank
    target = eligible[:k]
    issues = []
    hits = None
    matches = None
    if "returned" in data:
        returned = data["returned"]
        if not isinstance(returned, list):
            raise ValueError("returned must list IDs")
        seen = set()
        for i, raw_id in enumerate(returned):
            key = name(raw_id, "returned ID")
            faults = list(findings.get(key, ["unknown"]))
            if key in seen:
                faults.append("duplicate")
            if i >= k:
                faults.append("over_limit")
            if faults:
                issues.append(dict(id=key, reasons=faults))
            seen.add(key)
        matches = returned == target
        hits = len(set(target) & seen)
    stamp = hashlib.sha256(
        json.dumps(
            [VERSION, c], sort_keys=True, ensure_ascii=True, separators=(",", ":")
        ).encode("ascii")
    ).hexdigest()
    return dict(
        context_hash=stamp,
        visible=len(eligible),
        candidates=len(ranked),
        failures=dict(sorted(counts.items())),
        top=target,
        post_filter=prefix[:k],
        missed_after_limit=target[len(prefix[:k]) :],
        required_depth=required,
        returned_issues=issues,
        exact=matches,
        hits=hits,
    )


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("file", help="JSON request or audit")
    p.add_argument(
        "--filter", action="store_true", help="compile a request object to Qdrant JSON"
    )
    p.add_argument(
        "--strict",
        action="store_true",
        help="also fail on reordered results or missing post-filter hits",
    )
    a = p.parse_args(argv)
    try:
        with open(a.file, encoding="utf-8") as f:
            obj = json.load(f)
        result = qdrant_filter(obj) if a.filter else audit(obj)
        failures = []
        if not a.filter:
            result["observed"] = (
                {k: result[k] for k in ("exact", "returned_issues", "hits")}
                if "returned" in obj
                else None
            )
            result["simulated"] = {
                k: result[k]
                for k in ("post_filter", "missed_after_limit", "required_depth")
            }
            if result["returned_issues"]:
                failures.append("observed_invalid_ids")
            if a.strict and result["exact"] is False:
                failures.append("observed_order_or_coverage")
            if a.strict and result["missed_after_limit"]:
                failures.append("simulated_cutoff_loss")
            result["exit_reasons"] = failures
        print(json.dumps(result, indent=2, allow_nan=False))
        return int(bool(failures))
    except (OSError, ValueError) as exc:
        p.error(str(exc))


def _entry() -> int:
    """Run the sample from source or from the installed wheel, independent of cwd."""
    import sys
    from pathlib import Path

    if sys.argv[1:] != ["--demo"]:
        if sys.argv[1:] in (["--help"], ["-h"]):
            print("Run the bundled example with retrievallane --demo.")
        return main()
    samples = Path(__file__).resolve().parent
    if (
        not (samples / "example.json").is_file()
        or not (samples / "pyproject.toml").is_file()
    ):
        from importlib.metadata import distribution

        dist = distribution("ls787-retrievallane")
        suffix = "share/ls787/retrievallane/example.json"
        match = next((f for f in dist.files or [] if f.as_posix().endswith(suffix)), None)
        if match is None:
            raise SystemExit(
                "Demo data unavailable. Install a wheel or use the source directory."
            )
        samples = Path(str(dist.locate_file(match))).parent
    return main([str(samples / "example.json")])


if __name__ == "__main__":
    raise SystemExit(_entry())
