import io
import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from pathlib import Path

from factwindow import Key, Ledger, edge_events, main, utc


def day(i):
    return f"2026-01-{i:02d}T00:00:00Z"


K = Key("scope", "person", "project")


def event(**kw):
    return {
        **vars(K),
        "event": "e1",
        "claim": "c1",
        "op": "assert",
        "known": day(3),
        "since": day(2),
        "value": "blue",
        **kw,
    }


def withdrawal():
    return dict(**vars(K), event="w", claim="c1", op="withdraw", known=day(7))


def edge():
    return dict(
        uuid="e",
        name="project",
        source_node_uuid="person",
        target_node_uuid="green",
        group_id="scope",
        created_at=day(2),
        valid_at=day(1),
        invalid_at=day(5),
        expired_at=day(7),
    )


class Records(unittest.TestCase):
    def setUp(self):
        self.db = Ledger()
        self.addCleanup(self.db.close)

    def read(self, t=5, c=6):
        return self.db.at(K, effective=day(t), known=day(c), explain=True)

    def test_backfill(self):
        self.db.append([event()])
        early = self.read(2, 2)
        self.assertEqual(early["status"], "absent")
        self.assertFalse(early["excluded"])
        self.assertEqual(self.read(2, 3)["status"], "consistent")

    def test_end_exclusive(self):
        self.db.append([event(until=day(5))])
        self.assertEqual(self.read()["excluded"][0]["reason"], "ended")
        self.assertEqual(self.read(4)["claims"][0]["value"], "blue")

    def test_future(self):
        self.db.append([event(since=day(8))])
        self.assertEqual(self.read()["excluded"][0]["reason"], "future")

    def test_new_revision_does_not_resurrect(self):
        self.db.append([event(event="e2", known=day(6), until=day(4)), event()])
        self.assertEqual(self.read()["status"], "absent")
        self.assertEqual(self.read(c=5)["status"], "consistent")

    def test_withdraw(self):
        self.db.append([withdrawal(), event()])
        self.assertEqual(self.read(c=7)["excluded"][0]["reason"], "withdrawn")
        self.assertEqual(self.read(c=6)["status"], "consistent")

    def test_scope(self):
        self.db.append(
            [
                event(scope="other"),
                event(subject="other", event="e2"),
                event(relation="other", event="e3"),
            ]
        )
        self.assertEqual(self.read()["status"], "absent")

    def test_agreement_keeps_provenance(self):
        self.db.append([event(), event(claim="c2", event="x", source="check")])
        out = self.read()
        self.assertEqual(out["status"], "consistent")
        self.assertEqual(len(out["claims"]), 2)

    def test_conflict(self):
        self.db.append([event(), event(claim="c2", value="red", event="x")])
        self.assertEqual(self.read()["status"], "conflict")

    def test_distinct_types(self):
        self.db.append([event(value=1), event(claim="c2", value=True, event="x")])
        self.assertEqual(self.read()["status"], "conflict")

    def test_idempotency(self):
        self.db.append([event(value={"a": 1, "b": 2})])
        receipt = self.db.append(
            [event(known="2026-01-03T01:00:00+01:00", value={"b": 2, "a": 1})]
        )
        self.assertEqual(receipt, dict(added=0, duplicates=1))

    def test_no_partial_append(self):
        with self.assertRaises(ValueError):
            self.db.append([event(), event(value="other")])
        self.assertEqual(self.read()["status"], "absent")
        with self.assertRaises(ValueError):
            self.db.append([event(), event(event="e2")])
        self.assertEqual(self.read()["status"], "absent")

    def test_rollback_generator_failure(self):
        def interrupted():
            yield event()
            raise RuntimeError("read failed")

        with self.assertRaises(RuntimeError):
            self.db.append(interrupted())
        self.assertEqual(self.read()["status"], "absent")

    def test_invalid_data(self):
        for patch in (
            dict(until=day(1)),
            dict(known="yesterday"),
            dict(unknown=3),
            dict(op="withdraw"),
            dict(claim=""),
            dict(value=float("nan")),
        ):
            with self.assertRaises(ValueError):
                self.db.append([event(**patch)])

    def test_microseconds(self):
        self.assertEqual(utc("2026-01-02T23:00:00.3-01:00"), "2026-01-03T00:00:00.300000Z")
        for bad in (
            "2026-01-01",
            "2026-02-30T12:00:00Z",
            "2026-01-01T00:00:00-00:00",
            "2026-01-01T00:00:00.1234567Z",
        ):
            with self.assertRaises(ValueError):
                utc(bad)

    def test_timeline(self):
        self.db.append(
            [
                event(until=day(6)),
                event(event="e3", claim="c3", since=day(4), until=day(7), value="red"),
            ]
        )
        out = self.db.timeline(K, start=day(1), stop=day(10), known=day(10))
        self.assertEqual(
            [x["status"] for x in out],
            ["absent", "consistent", "conflict", "consistent", "absent"],
        )
        for a, b in zip(out, out[1:]):
            self.assertEqual(a["stop"], b["start"])

    def test_abutting_intervals(self):
        self.db.append(
            [event(until=day(6)), event(event="e3", claim="c3", since=day(6), value="red")]
        )
        out = self.db.timeline(K, start=day(4), stop=day(8), known=day(6))
        self.assertEqual([x["status"] for x in out], ["consistent", "consistent"])

    def test_empty_range(self):
        self.assertEqual(
            self.db.timeline(K, start=day(1), stop=day(5), known=day(7))[0]["status"],
            "absent",
        )
        with self.assertRaises(ValueError):
            self.db.timeline(K, start=day(1), stop=day(1), known=day(7))

    def test_edge(self):
        self.db.append(edge_events(edge()))
        self.assertEqual(self.read(3, 6)["claims"][0]["value"], "green")
        self.assertEqual(self.read(3, 7)["status"], "absent")
        self.assertEqual(self.read(5, 6)["status"], "absent")

    def test_unknown_start(self):
        with self.assertRaises(ValueError):
            edge_events({**edge(), "valid_at": None})
        with self.assertRaises(ValueError):
            edge_events({**edge(), "expired_at": day(2)})

    def test_writer_replay_and_read_only(self):
        with tempfile.TemporaryDirectory() as d:
            name = str(Path(d) / "ledger ? x.db")
            with Ledger(name):
                pass

            def persist(_):
                with Ledger(name) as db:
                    return db.append([event()])["added"]

            with ThreadPoolExecutor(3) as pool:
                self.assertEqual(sum(pool.map(persist, range(8))), 1)
            with Ledger(name, readonly=True) as db:
                self.assertEqual(len(db.snapshot(K, day(4))), 1)
                with self.assertRaises(sqlite3.OperationalError):
                    db.append([withdrawal()])

    def test_cli(self):
        with tempfile.TemporaryDirectory() as d, redirect_stdout(io.StringIO()) as s:
            name = str(Path(d) / "data.db")
            f = Path(d) / "values"
            f.write_text(json.dumps(event()))
            self.assertEqual(main(["append", name, str(f)]), 0)
            s.truncate(0)
            s.seek(0)
            f.write_text(json.dumps(dict(**vars(K), effective=day(3), known=day(4))))
            self.assertEqual(main(["query", name, str(f)]), 0)
            self.assertEqual(json.loads(s.getvalue())["status"], "consistent")
