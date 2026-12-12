import io
import json
import random
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from pathlib import Path

from writefold import Batch

HERE = Path(__file__).parent


def raw():
    return json.loads((HERE / "example.json").read_text())


def embed(scope, texts):
    return [[1 if scope == "one" else 2, len(t)] for t in texts]


class Writes(unittest.TestCase):
    def setUp(self):
        self.batch = Batch(raw())
        self.done = self.batch.collect(embed)

    def test_example(self):
        self.assertEqual(
            self.batch.plan()["counts"],
            dict(
                events=5,
                replays=0,
                overwritten=1,
                puts=3,
                deletes=1,
                jobs=2,
                shared=1,
                ready=0,
            ),
        )
        rows = self.batch.materialize(self.done)
        self.assertEqual(rows[2]["events"], ["e3", "e4"])
        self.assertIsNone(rows[2]["vector"])
        self.assertNotEqual(rows[0]["value"], rows[1]["value"])
        self.assertEqual(rows[0]["vector"], rows[1]["vector"])
        self.assertNotEqual(rows[0]["job"], rows[-1]["job"])
        self.assertNotEqual(rows[0]["vector"], rows[-1]["vector"])

    def test_delete_is_final(self):
        d = raw()
        d["writes"] = [d["writes"][3]]
        r = Batch(d)
        self.assertEqual(r.plan()["batches"], [])
        self.assertIsNone(r.materialize([])[0]["value"])

    def test_late_retries(self):
        d = raw()
        d["writes"].append(d["writes"][2])
        b = Batch(d)
        self.assertEqual(b.plan()["counts"]["replays"], 1)
        self.assertIsNone(b.materialize(b.collect(embed))[2]["value"])

    def test_event_conflict(self):
        d = raw()
        d["writes"][1]["event"] = "e1"
        with self.assertRaisesRegex(ValueError, "conflicting"):
            Batch(d)

    def test_stale_receipt(self):
        for d in (
            dict(raw(), model="new"),
            dict(raw(), dimension=3),
            dict(raw(), writes=raw()["writes"][::-1]),
        ):
            with self.assertRaises(ValueError):
                Batch(d).plan(self.done)

    def test_idempotent_receipts(self):
        self.assertEqual(
            self.batch.materialize(self.done), self.batch.materialize(self.done * 2)
        )
        with self.assertRaises(ValueError):
            self.batch.plan(self.done + [dict(self.done[0], vector=[4.0, 4.0])])

    def test_bad_coordinates(self):
        for vec in (
            None,
            [0, 0],
            [1],
            [float("inf"), 2],
            [1, "2"],
            [True, 2],
            [2**1025, 1],
        ):
            with self.assertRaises(ValueError):
                self.batch.plan([dict(self.done[0], vector=vec)])

    def test_reject_partial(self):
        with self.assertRaises(ValueError):
            self.batch.materialize(self.done[1:])
        with self.assertRaises(ValueError):
            self.batch.plan([dict(self.done[0], job="unknown")])

    def test_checkpoint(self):
        saved = []

        def worker(scope, texts):
            if scope == "two":
                raise RuntimeError("worker down")
            return embed(scope, texts)

        with self.assertRaises(RuntimeError):
            self.batch.collect(worker, save=saved.append)
        self.assertEqual(len(saved), 1)
        calls = []

        def resume(scope, texts):
            calls.append(scope)
            return embed(scope, texts)

        self.assertEqual(self.batch.collect(resume, saved), self.done)
        self.assertEqual(calls, ["two"])

    def test_no_partial_save_of_malformed_response(self):
        saved = []
        for response in ([], [[1, 1], [2, 2]], [[False, 1]]):
            with self.assertRaises(ValueError):
                self.batch.collect(lambda s, t, v=response: v, save=saved.append)
        self.assertFalse(saved)

    def test_input_ownership(self):
        d = raw()
        b = Batch(d)
        d["writes"][0]["value"]["source"] = "abc"
        first = b.materialize(self.done)
        first[0]["value"]["text"] = "different"
        first[0]["vector"].clear()
        self.assertNotEqual(first[0]["vector"], first[1]["vector"])
        self.assertEqual(b.materialize(self.done), self.batch.materialize(self.done))

    def test_utf8_budget(self):
        d = raw()
        d["writes"][0]["value"]["text"] = "中文"
        d["max_bytes"] = 5
        with self.assertRaises(ValueError):
            Batch(d)
        d["max_bytes"] = 10
        self.assertEqual(len(Batch(d).plan()["batches"]), 3)
        d["max_bytes"] = 11
        self.assertEqual(len(Batch(d).plan()["batches"]), 2)
        self.assertEqual(len(Batch(dict(d, max_items=1)).plan()["batches"]), 3)

    def test_invalid_inputs(self):
        for change in (
            dict(max_bytes=True),
            dict(dimension=-1),
            dict(max_items=0),
            dict(writes={}),
            dict(extra=1),
            dict(model=" "),
        ):
            with self.assertRaises(ValueError):
                Batch(dict(raw(), **change))
        op = raw()["writes"][0]
        for new in (
            {"value": False},
            {"value": {"extra": "no text"}},
            {"scope": ""},
            {"key": {}},
            {"value": {"text": "x", "a": float("nan")}},
        ):
            with self.assertRaises(ValueError):
                Batch(dict(raw(), writes=[dict(op, **new)]))

    def test_empty(self):
        self.assertEqual(Batch(dict(raw(), writes=[])).waves([]), [])

    def test_randomized_equivalence(self):
        r = random.Random(719)
        for _ in range(42):
            d = raw()
            ops = []
            state = {}
            for i in range(90):
                scope = r.choice(["one", "other", "three"])
                key = str(r.randrange(18))
                value = (
                    dict(text=r.choice(["abc", "zé", "q", "q "]), n=i)
                    if r.random() > 0.20
                    else None
                )
                state[scope, key] = deepcopy(value)
                ops.append(dict(scope=scope, key=key, event=str(i), value=value))
            b = Batch(dict(d, writes=ops))
            got = {}
            for wave in b.waves(b.collect(embed)):
                texts = set()
                for row in wave["rows"]:
                    self.assertEqual(row["scope"], wave["scope"])
                    got[row["scope"], row["key"]] = row["value"]
                    if row["value"] is not None:
                        text = row["value"]["text"]
                        self.assertNotIn(text, texts)
                        texts.add(text)
                        self.assertEqual(row["vector"], embed(row["scope"], [text])[0])
            self.assertEqual(got, state)

    def test_cli(self):
        from writefold import main

        f = str(HERE / "example.json")
        got = str(HERE / "example-receipts.json")
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(main([f]), 0)
            self.assertEqual(main([f, "--receipts", got, "--output", "waves"]), 0)
            with self.assertRaises(SystemExit):
                main([f, "--output", "rows"])
