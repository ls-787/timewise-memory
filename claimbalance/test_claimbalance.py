import io
import json
import random
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from claimbalance import analyze, main

HERE = Path(__file__).with_name("example.json")


def item(uid="a", weight=1, sources=("log",), stance="for"):
    return dict(id=uid, weight=weight, sources=list(sources), stance=stance)


def case(*items):
    return dict(claim="desk", evidence=list(items))


def brute(records):
    scores = []
    for n in range(1 << len(records)):
        total = net = 0
        seen = set()
        for i, r in enumerate(records):
            if n & (1 << i):
                if seen.intersection(r["sources"]):
                    break
                seen.update(r["sources"])
                total += r["weight"]
                net += r["weight"] * (1 if r["stance"] == "for" else -1)
        else:
            scores.append((total, net))
    top = max(scores)[0]
    vals = [s for v, s in scores if v == top]
    return top, min(vals), max(vals)


class Balance(unittest.TestCase):
    def test_example(self):
        r = analyze(json.loads(HERE.read_text()), without_each=True)
        self.assertEqual(r["naive_net"], 1)
        self.assertEqual(r["decision"]["status"], "review")
        self.assertEqual((r["decision"]["minimum"], r["decision"]["maximum"]), (-4, 2))
        self.assertEqual(r["sensitive"], ["snapshot"])

    def test_duplicate_origin(self):
        r = analyze(case(*[item(str(i)) for i in range(250)]))
        self.assertEqual(r["decision"]["weight"], 1)
        self.assertEqual(r["naive_net"], 250)
        self.assertIsNone(r["without"])

    def test_alternate_sign(self):
        r = analyze(case(item(), item("b", stance="against")))["decision"]
        self.assertEqual((r["lower"], r["upper"]), (["b"], ["a"]))
        self.assertEqual((r["minimum"], r["maximum"]), (-1, 1))

    def test_fixed_margin(self):
        data = case(item(weight=4), item("n", 2, ["z"], "against"))
        self.assertEqual(analyze(dict(data, threshold=2))["decision"]["status"], "for")
        self.assertEqual(analyze(dict(data, threshold=3))["decision"]["status"], "review")

    def test_stronger(self):
        d = case(item(), item("n", 2, stance="against"))
        self.assertEqual(analyze(d)["decision"]["status"], "against")

    def test_indirect_chain(self):
        d = case(
            item("a", 3, ["x"]), item("both", 5, ["x", "y"], "against"), item("c", 3, ["y"])
        )
        self.assertEqual(analyze(d)["decision"]["weight"], 6)
        self.assertEqual(analyze(d)["decision"]["lower"], ["a", "c"])

    def test_single_removal(self):
        r = analyze(case(item()), without_each=True)
        self.assertEqual(r["sensitive"], ["log"])
        self.assertEqual(r["without"]["log"]["status"], "review")

    def test_many_components(self):
        d = case(*[item(str(i), 1, [str(i)]) for i in range(1200)])
        out = analyze(d)
        self.assertEqual(out["blocks"], 1200)
        self.assertEqual(out["decision"]["weight"], 1200)

    def test_empty(self):
        r = analyze(case(), without_each=True)
        self.assertEqual(r["sensitive"], [])
        self.assertEqual(r["decision"]["status"], "review")
        self.assertEqual(r["decision"]["weight"], 0)

    def test_invalid_sources(self):
        for row in (
            item(sources=[]),
            item(sources=[" ", "a"]),
            item(sources=["a", "a"]),
            dict(item(), sources="abc"),
        ):
            with self.assertRaises(ValueError):
                analyze(case(row))

    def test_invalid_fields(self):
        for d in (
            case(item(" "), item()),
            case(item(weight=False)),
            case(item(weight=0)),
            case(item(stance="both")),
            case(item(), item()),
            case(dict(item(), more=1)),
            dict(case(), claim=None),
            dict(case(), threshold=0),
        ):
            with self.assertRaises(ValueError):
                analyze(d)

    def test_budget(self):
        with self.assertRaisesRegex(ValueError, "budget"):
            analyze(case(item()), budget=1)

    def test_repeatability(self):
        d = json.loads(HERE.read_text())
        before = analyze(d, without_each=True)
        d["evidence"].reverse()
        for row in d["evidence"]:
            row["sources"].reverse()
        self.assertEqual(analyze(d, without_each=True), before)

    def test_oversized_weights(self):
        self.assertEqual(analyze(case(item(weight=2**160)))["decision"]["maximum"], 2**160)

    def test_compare_exhaustive_witnesses(self):
        rng = random.Random(42)
        for _ in range(110):
            items = [
                item(
                    str(i),
                    rng.randrange(1, 6),
                    rng.sample("abcde", rng.randint(1, 3)),
                    rng.choice(["for", "against"]),
                )
                for i in range(rng.randint(1, 8))
            ]
            r = analyze(case(*items), without_each=True)
            for key, sel in [(None, r["decision"]), *r["without"].items()]:
                valid = [row for row in items if key not in row["sources"]]
                self.assertEqual(
                    (sel["weight"], sel["minimum"], sel["maximum"]), brute(valid)
                )
                for side, score in [("lower", "minimum"), ("upper", "maximum")]:
                    records = [v for v in valid if v["id"] in sel[side]]
                    sources = [s for v in records for s in v["sources"]]
                    self.assertEqual(len(sources), len(set(sources)))
                    self.assertEqual(sel["weight"], sum(v["weight"] for v in records))
                    self.assertEqual(
                        sel[score],
                        sum(
                            v["weight"] * (1 if v["stance"] == "for" else -1)
                            for v in records
                        ),
                    )

    def test_cli(self):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(main([str(HERE), "--without-each"]), 0)
            self.assertEqual(main([str(HERE), "--strict"]), 1)
            with self.assertRaises(SystemExit):
                main([str(HERE), "--budget", "0"])
