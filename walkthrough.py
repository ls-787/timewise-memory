"""Review a dated override, keep revision IDs and replay a late desk correction."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
for name in ("retirecheck", "factwindow", "claimbalance"):
    sys.path.insert(0, str(HERE / name))

from claimbalance import analyze
from factwindow import Key, Ledger, normalize, utc
from retirecheck import project, review


def revision_rows(
    original: dict[str, Any], correction: dict[str, Any]
) -> list[dict[str, Any]]:
    """Convert this one temporary, exclusive override into a close, a new claim and a continuation."""
    first, second = map(normalize, (original, correction))
    if first["op"] != "assert" or second["op"] != "assert":
        raise ValueError("expected two assertions")
    if (
        Key.from_mapping(first) != Key.from_mapping(second)
        or first["claim"] != second["claim"]
    ):
        raise ValueError("expected one claim on the same subject and relation")
    if (
        first["known"] >= second["known"]
        or first["event"] == second["event"]
        or not first.get("source")
        or not second.get("source")
    ):
        raise ValueError(
            "need two distinct revisions with sources and actual observation times"
        )

    def edge(row, ident):
        return dict(
            uuid=ident,
            group_id=row["scope"],
            name=row["relation"],
            source_node_uuid=row["subject"],
            target_node_uuid=row["value"],
            episodes=[row["source"]],
            valid_at=row["since"],
            invalid_at=row["until"],
        )

    new_claim = second["claim"] + "/override/" + second["event"]
    inputs = dict(
        existing=[edge(first, first["claim"])],
        incoming=edge(second, new_claim),
        policy={first["relation"]: "one"},
        proposed=[first["claim"]],
    )
    audit = review(inputs)
    if not audit["ready"] or audit["decisions"][0]["action"] != "split":
        raise ValueError("requires a single temporary split")
    changed = project(inputs, audit["token"])
    (continuation,) = changed["continuations"]
    rows = []
    for e in changed["edges"]:
        link = e["uuid"]
        # A new observation gets a new event ID even if its underlying edge was retained.
        rev = {
            first["claim"]: second["event"] + "/close",
            new_claim: second["event"],
            continuation: second["event"] + "/resume",
        }[link]
        rows.append(
            normalize(
                dict(
                    scope=e["group_id"],
                    subject=e["source_node_uuid"],
                    relation=e["name"],
                    claim=link,
                    event=rev,
                    source=e["episodes"][0],
                    known=second["known"],
                    op="assert",
                    value=e["target_node_uuid"],
                    since=e["valid_at"],
                    until=e["invalid_at"],
                )
            )
        )
    return rows


def scenario() -> dict[str, Any]:
    fixture = json.loads((HERE / "factwindow" / "example.json").read_text(encoding="utf-8"))
    correction, original, booking = fixture["events"]
    early, late, _ = fixture["queries"]
    key = Key.from_mapping(early)
    entries = revision_rows(original, correction)
    withdrawal = dict(
        **vars(key),
        claim=booking["claim"],
        event="book-2",
        op="withdraw",
        known="2026-05-10T10:00:00Z",
        source="reservation-retraction",
    )
    with Ledger() as ledger:
        ledger.append([original, booking])
        ledger.append(entries)
        ledger.append([withdrawal])
        # Ask history after ingesting all changes, including the later withdrawal.
        first = ledger.at(key, effective=early["effective"], known=early["known"])
        now = ledger.at(key, effective=early["effective"], known=late["known"])
        after = ledger.at(key, effective=early["effective"], known=withdrawal["known"])
        restored = ledger.at(key, effective="2026-05-06T00:00:00Z", known=late["known"])
        replay = ledger.append(entries)

    def readout(row):
        return {x["event"]: x["value"] for x in row["claims"]}

    if (
        readout(first) != {"badge-1": "B7", "book-1": "B7"}
        or readout(now) != {"badge-2": "C4", "book-1": "B7"}
        or readout(after) != {"badge-2": "C4"}
        or readout(restored) != {"badge-2/resume": "B7", "book-1": "B7"}
        or replay["duplicates"] != 3
        or any(e["known"] != utc(correction["known"]) for e in entries)
    ):
        raise RuntimeError("historical evidence drift")
    ballot = analyze(
        dict(
            claim="desk equals B7",
            evidence=[
                dict(
                    id=r["event"],
                    weight=1,
                    sources=[r["source"]],
                    stance="for" if r["value"] == "B7" else "against",
                )
                for r in now["claims"]
            ],
        ),
        without_each=True,
    )
    if ballot["decision"]["status"] != "review":
        raise RuntimeError("unreviewed conflict")
    return dict(
        early=first,
        late=now,
        after_withdrawal=after,
        restored=restored,
        revisions=entries,
        withdrawal=withdrawal,
        review=ballot,
        repeat_import=replay,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--json", action="store_true")
    args = p.parse_args()
    out = scenario()
    if args.json:
        print(json.dumps(out, indent=2))
        return
    print("Mira's desk on May 5, 16:00 UTC")
    print("Known by   Badge           Reservation     Result")
    for name in ("early", "late"):
        point = out[name]
        by_id = {r["event"]: r["value"] for r in point["claims"]}
        badge = next(e for e in by_id if e.startswith("badge-"))
        print(
            f"{point['known'][5:10]}      {by_id[badge]} ({badge})    {by_id['book-1']} (book-1)     {point['status']}"
        )
    back = next(r for r in out["restored"]["claims"] if r["event"].endswith("/resume"))
    print(f"May 6 at 00:00 UTC, {back['event']} restores {back['value']}.")
    print("Conflicting evidence requires review.")


if __name__ == "__main__":
    main()
