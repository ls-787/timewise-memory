# Reconstruct a late correction without overwriting history

Run `python walkthrough.py` in this directory for a compact table. Add `--json` to inspect exact event IDs and intervals. The [fixture](factwindow/example.json) and [implementation](walkthrough.py) are local. No live graph or external account is needed.

## Two clocks for the same desk

A badge and a reservation both indicate B7 for May 5. A later correction says that the badge should read C4 for a limited interval. An independent reservation may still disagree.

```text
Effective time, interpreted after the May 9 correction
May 1   May 2                          May 6        May 8
  B7   |      C4 until May 6 00:00    |      B7 resumes
                             May 5    |             |
Reservation                    |--------- B7 -------|

Knowledge time
May 1 initial badge → May 2 reservation → May 9 correction → May 10 retraction
```

| Observation | What the application records |
| --- | --- |
| May 1, 12:00 UTC | Badge assertion `badge-1`, effective from May 1 |
| May 2, 08:00 UTC | Independent reservation `book-1` for May 5–8 |
| May 9, 09:00 UTC | Revise the previous edge with `badge-2/close`, assert C4 as `badge-2` and append a separate `badge-2/resume` for B7 |
| May 10, 10:00 UTC | Withdraw the reservation with `book-2`, preserving older snapshots |

At a May 6 knowledge cutoff a May 5 query yields both original B7 records. At a May 9 cutoff the badge says C4 while the reservation still says B7. [Claimbalance](claimbalance/) treats the two accounts as independent and equally weighted for this exercise, returning review. After the May 10 withdrawal only the corrected assertion remains for May 5. Querying a historical cutoff still returns the earlier answer.

## Bring your own edge exports

1. Export the **complete neighborhood** including scope, subject, relation, targets, validity bounds, provenance and actual observation timestamps. In [Retirecheck](retirecheck/) declare only single-valued relations as exclusive. Compare a proposed retirement list with `review`. A blocked review requires more evidence.
2. Use `project(request, report["token"])` after a ready review. This yields a candidate effective-time view. It does not make up ingestion times. The conversion `revision_rows` demonstrates a restricted case with one earlier assertion, one shorter temporary override and a trustworthy common claim identifier. It rejects unmatched scopes, reused event IDs and non-splits.
3. In [Factwindow](factwindow/) a claim ID is stable across revisions. The old edge needs a **fresh event ID** to revise its end. The override and continuation need separate claim IDs to keep all intervals visible in a snapshot. Use stable IDs across retries. Supply the correction's real observation time for all three changes. An export containing only the final graph cannot recover earlier versions. Keep provenance for both the original and the override.
4. Append the three events as one transaction. The walkthrough imports the same revision batch twice and checks for three duplicates and zero new inserts. Re-run the earlier point lookup after importing a withdrawal. Confirm that neither time equality nor a matching UUID silently rewrites history.
5. Check your own store separately. This script performs no external writes and does not verify permissions, company policies, real-world attendance or deletion from backups.

For a new project, start from [Factwindow's ledger API](factwindow/#keep-a-local-history) for historical lookup or [the review input](retirecheck/#build-a-review-input) for proposed changes. The standalone Factwindow example shows a replacement claim. The walkthrough preserves the original interval on both sides of the temporary correction.

## Check the reference experiments

- [4,860 point queries and fault injection](factwindow/BENCHMARK.md) check ordering of validity and revision selection.
- [Graphiti date operations](retirecheck/BENCHMARK.md) check scope and continuation behavior.
- [Independent CP-SAT model](claimbalance/BENCHMARK.md) checks provenance overlap and sensitivity.
- [Concurrent profile edits](memorypatch/BENCHMARK.md) compare line layout, field recursion, declared policy and stale whole writes.

[Home](README.md) · [中文入口](README.zh-CN.md) · [Choose a version](INSTALL.md)
