from __future__ import annotations

import io
import json
import random
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from entitybridge import main, reconcile


def brute(weights, rows, used, ban):
    if not rows:
        return 0
    a, *tail = rows
    return max(
        [brute(weights, tail, used, ban)]
        + [
            s + brute(weights, tail, used | {b}, ban)
            for (k, b), s in weights.items()
            if k == a and b not in used and (k, b) != ban
        ]
    )


example = Path(__file__).with_name("example.json")


def tiny():
    return dict(
        left=["a", "b"],
        right=["x", "y"],
        scores=[["a", "x", 11], ["a", "y", 9], ["b", "x", 10]],
    )


class Assignments(unittest.TestCase):
    def test_example(self):
        r = reconcile(json.loads(example.read_text()))
        self.assertEqual(len(r["review"]), 2)
        self.assertEqual(r["gain"], 61)
        self.assertEqual(r["accepted"], [["essay", "paper"], ["phone", "device"]])
        self.assertEqual(r["alternatives"][0]["loss"], 2)
        self.assertEqual(
            r["alternatives"][0]["add"], [["job-1", "task-b"], ["job-2", "task-a"]]
        )

    def test_avoid_greedy(self):
        r = reconcile(tiny())
        self.assertEqual(r["accepted"], [["a", "y"], ["b", "x"]])
        self.assertEqual(r["gain"], 19)
        self.assertEqual([x["loss"] for x in r["alternatives"]], [8, 8])

    def test_exact_threshold(self):
        self.assertEqual(reconcile(dict(tiny(), review=8))["accepted"], [])
        self.assertEqual(reconcile(dict(tiny(), floor=10))["accepted"], [["a", "x"]])
        self.assertFalse(reconcile(dict(tiny(), floor=11))["proposed"])

    def test_global_tie(self):
        r = reconcile(dict(tiny(), scores=[["a", "x", 2], ["a", "y", 1], ["b", "x", 1]]))
        self.assertEqual(r["gain"], 2)
        self.assertFalse(r["accepted"])
        self.assertTrue(all(z["loss"] == 0 for z in r["alternatives"]))

    def test_no_access(self):
        d = tiny()
        self.assertEqual(
            reconcile(dict(d, cannot=[["a", "x"], ["b", "x"]]))["accepted"], [["a", "y"]]
        )

    def test_hard_anchor(self):
        r = reconcile(dict(tiny(), must=[["a", "x"]], floor=100))
        self.assertEqual(r["accepted"], [["a", "x"]])
        self.assertEqual(r["gain"], 0)
        self.assertEqual(r["unresolved_left"], ["b"])

    def test_inconsistent_anchors(self):
        for extra in (
            dict(must=[["a", "x"], ["b", "x"]]),
            dict(must=[["a", "x"]], cannot=[["a", "x"]]),
            dict(must=[["a", "x"], ["a", "y"]]),
            dict(must=[["b", "y"]]),
        ):
            with self.assertRaises(ValueError):
                reconcile(dict(tiny(), **extra))

    def test_bad_candidates(self):
        for scores in (
            None,
            [["a", "x", 1]] * 2,
            [["a", "x", 1.0]],
            [["a", "x", -1]],
            [["c", "y", 3]],
            [["a", "x", True]],
            [["a", "x"]],
        ):
            with self.assertRaises(ValueError):
                reconcile(dict(tiny(), scores=scores))

    def test_inputs(self):
        for edit in (
            dict(left=["a", "a"]),
            dict(right="xy"),
            dict(review=False),
            dict(extra=True),
            dict(cannot=[["z", "x"]]),
        ):
            with self.assertRaises(ValueError):
                reconcile(dict(tiny(), **edit))

    def test_spend(self):
        self.assertEqual(reconcile(tiny(), budget=24)["work_bound"], 24)
        with self.assertRaises(ValueError):
            reconcile(tiny(), budget=23)

    def test_empty(self):
        d = dict(left=[], right=["1", "2"], scores=[])
        self.assertEqual(reconcile(d, budget=0)["unresolved_right"], ["1", "2"])

    def test_flip(self):
        t = dict(tiny(), right=["x"], scores=[["a", "x", 20], ["b", "x", 23]])
        r = reconcile(t)
        self.assertEqual(r["alternatives"][0]["add"], [["a", "x"]])
        self.assertEqual(r["alternatives"][0]["loss"], 3)

    def test_distinct_id_spaces(self):
        d = dict(left=["a", "b"], right=["a", "b"], scores=[["a", "b", 42], ["b", "a", 1]])
        self.assertEqual(reconcile(d)["blocks"], 2)

    def test_large_integers(self):
        d = tiny()
        d["scores"][0][2] = 2**160
        self.assertEqual(reconcile(d)["alternatives"][0]["loss"], 2**160 - 19)

    def test_enumerated_and_counterfactual(self):
        r = random.Random(1909)
        for _ in range(230):
            left = list("abcd")[: r.randint(1, 4)]
            right = list("ABCDE")[: r.randint(1, 5)]
            scores = {
                (a, b): r.randint(1, 20) for a in left for b in right if r.random() < 0.65
            }
            d = dict(
                left=left, right=right, scores=[[a, b, v] for (a, b), v in scores.items()]
            )
            sol = reconcile(d)
            self.assertEqual(sol["gain"], brute(scores, left, set(), None))
            d["scores"].reverse()
            self.assertEqual(sol, reconcile(d))
            for decision in sol["alternatives"]:
                ban = tuple(decision["pair"])
                alt = brute(scores, left, set(), ban)
                self.assertEqual(sol["gain"] - alt, decision["loss"])
                chosen = set(map(tuple, sol["proposed"])) - set(
                    map(tuple, decision["remove"])
                ) | set(map(tuple, decision["add"]))
                self.assertNotIn(ban, chosen)
                self.assertEqual(len(chosen), len({x for x, y in chosen}))
                self.assertEqual(len(chosen), len({y for x, y in chosen}))
                self.assertEqual(sum(scores[e] for e in chosen), alt)

    def test_cli(self):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(main([str(example)]), 0)
            self.assertEqual(main([str(example), "--strict"]), 1)
            with self.assertRaises(SystemExit):
                main([str(example), "--budget", "1"])
