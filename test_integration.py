import json
import unittest
from walkthrough import HERE, revision_rows, scenario


class RevisionBridge(unittest.TestCase):
    def setUp(self):
        records = json.loads((HERE / "factwindow" / "example.json").read_text())["events"]
        self.new, self.old, self.other = records

    def test_ids_and_observation_time(self):
        rows = revision_rows(self.old, self.new)
        self.assertEqual(
            {r["event"] for r in rows}, {"badge-2", "badge-2/close", "badge-2/resume"}
        )
        self.assertEqual({r["known"] for r in rows}, {"2026-05-09T09:00:00.000000Z"})
        self.assertEqual(len({r["claim"] for r in rows}), 3)
        self.assertEqual(
            next(r["event"] for r in rows if r["claim"] == "badge"), "badge-2/close"
        )

    def test_unrelated_or_out_of_order_change(self):
        for field in (
            dict(scope="elsewhere"),
            dict(event=self.old["event"]),
            dict(known=self.old["known"]),
            dict(claim="different"),
            dict(until=None),
            dict(source=""),
        ):
            with self.assertRaises(ValueError):
                revision_rows(self.old, dict(self.new, **field))

    def test_history_after_withdrawal(self):
        out = scenario()
        self.assertEqual(
            [out[k]["status"] for k in ("early", "late", "after_withdrawal", "restored")],
            ["consistent", "conflict", "consistent", "consistent"],
        )
        self.assertEqual(out["early"]["effective"], out["late"]["effective"])
        self.assertEqual(out["repeat_import"]["added"], 0)
        self.assertEqual(out["review"]["decision"]["status"], "review")
