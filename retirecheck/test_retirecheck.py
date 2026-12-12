import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from retirecheck import main, project, review


def stamp(n):
    return f"2026-05-{n:02d}T00:00:00Z"


class Proposals(unittest.TestCase):
    def setUp(self):
        self.req = json.loads(Path("example.json").read_text())
        self.old = self.req["existing"][0]
        self.new = self.req["incoming"]

    def action(self):
        return review(self.req)["decisions"][0]["action"]

    def test_split(self):
        r = review(self.req)
        self.assertTrue(r["ready"])
        self.assertEqual(self.action(), "split")
        out = project(self.req, r["token"])
        self.assertEqual(len(out["edges"]), 4)
        self.assertEqual(out["edges"][1]["episodes"], ["booking-1"])
        self.assertEqual(out["edges"][1]["target_node_uuid"], "B7")
        self.assertIsNone(out["edges"][1]["invalid_at"])
        child = out["edges"][1]["uuid"]
        self.assertEqual(out["continuations"][child]["parent"], "old")
        self.assertEqual(out, project(self.req, r["token"]))

    def test_no_shared_state(self):
        p = project(self.req, review(self.req)["token"])
        p["edges"][1]["episodes"].append("new")
        self.assertEqual(self.old["episodes"], ["booking-1"])
        self.assertNotIn("invalid_at", self.old)

    def test_finite_tail(self):
        self.old["invalid_at"] = stamp(10)
        end = review(self.req)["decisions"][0]["continuation"]["invalid_at"]
        self.assertTrue(end.startswith("2026-05-10"))

    def test_permanent(self):
        del self.new["invalid_at"]
        self.assertEqual(self.action(), "trim")

    def test_end_on_boundary(self):
        self.old["invalid_at"] = stamp(5)
        self.assertEqual(self.action(), "keep")
        self.assertEqual(review(self.req)["unexpected"], ["old"])
        self.old["invalid_at"] = stamp(8)
        self.assertEqual(self.action(), "trim")

    def test_stale(self):
        token = review(self.req)["token"]
        self.old["episodes"].append("update")
        with self.assertRaisesRegex(ValueError, "stale"):
            project(self.req, token)

    def test_other_entity(self):
        self.req["proposed"].append("other")
        record = review(self.req)
        self.assertFalse(record["ready"])
        self.assertEqual(record["unexpected"], ["other"])
        with self.assertRaises(ValueError):
            project(self.req, record["token"])

    def test_unrelated(self):
        for k in ("group_id", "source_node_uuid", "name"):
            prior = self.old[k]
            self.old[k] = "alt"
            self.assertEqual(self.action(), "keep")
            self.old[k] = prior

    def test_same_target(self):
        self.new["target_node_uuid"] = self.old["target_node_uuid"]
        self.assertEqual(self.action(), "keep")

    def test_missing(self):
        self.req["proposed"] = []
        self.assertEqual(review(self.req)["missing"], ["old"])

    def test_multi(self):
        self.req["policy"]["desk"] = "many"
        self.assertEqual(self.action(), "keep")

    def test_unknown(self):
        self.req["policy"] = {}
        self.assertEqual(self.action(), "review")

    def test_tied(self):
        self.old["valid_at"] = stamp(5)
        self.assertEqual(review(self.req)["review"], ["old"])

    def test_later(self):
        self.old["valid_at"] = stamp(6)
        self.assertEqual(self.action(), "review")
        self.old["valid_at"] = stamp(8)
        self.assertEqual(self.action(), "keep")

    def test_dates_absent(self):
        self.new["valid_at"] = None
        self.assertIn("undated_incoming", review(self.req)["reasons"])
        self.new["valid_at"] = stamp(5)
        self.old["valid_at"] = None
        self.assertEqual(self.action(), "review")

    def test_expired(self):
        self.old["expired_at"] = stamp(4)
        self.assertEqual(self.action(), "review")
        self.new["expired_at"] = stamp(6)
        with self.assertRaises(ValueError):
            review(self.req)

    def test_bad_time(self):
        for date in (stamp(5), stamp(4), "no date"):
            self.new["invalid_at"] = date
            with self.assertRaises(ValueError):
                review(self.req)

    def test_repeated_ids(self):
        for bad in (
            {"proposed": ["old", "old"]},
            {"existing": [self.old, self.old]},
            {"incoming": self.old},
        ):
            with self.assertRaises(ValueError):
                review({**self.req, **bad})

    def test_cli_block(self):
        self.req["proposed"] = ["other"]
        with (
            patch("sys.stdin", io.StringIO(json.dumps(self.req))),
            redirect_stdout(io.StringIO()) as out,
        ):
            self.assertEqual(main(["-"]), 1)
            self.assertEqual(json.loads(out.getvalue())["missing"], ["old"])
