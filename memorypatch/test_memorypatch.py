import io
import json
import random
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from memorypatch import load, main, merge


def snapshot(value):
    return dict(scope="s", facts={} if value is None else {"m": value})


def cfg(a, b, c, **options):
    return dict(base=snapshot(a), left=snapshot(b), right=snapshot(c), **options)


class Merger(unittest.TestCase):
    def test_distinct_fields(self):
        req = cfg({"x": 1}, {"x": 2}, {"x": 1, "y": True})
        self.assertEqual(merge(req)["snapshot"], snapshot(dict(x=2, y=True)))

    def test_nested(self):
        req = cfg({"v": {"x": 1}}, {"v": {"x": 2}}, {"v": {"y": 1, "x": 1}})
        self.assertEqual(merge(req)["snapshot"], snapshot({"v": {"x": 2, "y": 1}}))

    def test_simultaneous_add(self):
        self.assertEqual(
            merge(cfg(None, {"a": 1}, {"b": 1}))["conflicts"][0]["reason"], "add_add"
        )

    def test_remove(self):
        self.assertEqual(merge(cfg({}, None, {}))["snapshot"], snapshot(None))
        self.assertEqual(merge(cfg({}, None, None))["snapshot"], snapshot(None))

    def test_null_vs_missing(self):
        out = merge(cfg({"a": 1}, {}, {"a": None}))
        c = out["conflicts"][0]
        self.assertFalse(c["left"]["present"])
        self.assertEqual(c["right"], dict(present=True, value=None))

    def test_types(self):
        self.assertFalse(merge(cfg({"a": 1}, {"a": True}, {"a": 0}))["clean"])

    def test_two_writers(self):
        req = cfg(
            {"ids": ["a", "b"]},
            {"ids": ["a", "x"]},
            {"ids": ["a", "b", "c"]},
            sets=["/ids"],
        )
        self.assertEqual(merge(req)["snapshot"], snapshot({"ids": ["a", "c", "x"]}))

    def test_lists_atomic_by_default(self):
        self.assertFalse(merge(cfg({"e": []}, {"e": ["a"]}, {"e": ["b"]}))["clean"])

    def test_set_policy_duplicates(self):
        s = dict(ids=["b", "a", "b"])
        self.assertEqual(
            merge(cfg(s, s, s, sets=["/ids"]))["snapshot"], snapshot(dict(ids=["a", "b"]))
        )

    def test_invalid_set(self):
        with self.assertRaises(ValueError):
            merge(cfg({}, {"ids": [1]}, None, sets=["/ids"]))

    def test_coupled(self):
        out = merge(load("example-conflict.json"))
        self.assertEqual(out["conflicts"][0]["reason"], "atomic")
        self.assertIsNone(out["snapshot"])

    def test_resolve_delete(self):
        r = cfg({"k": 1}, None, {"k": 0})
        out = merge(r)
        self.assertEqual(out["conflicts"][0]["reason"], "delete_edit")
        rs = merge(r, dict(token=out["token"], choices={"/facts/m": "left"}))
        self.assertEqual(rs["snapshot"], snapshot(None))

    def test_redaction(self):
        out = merge(cfg({"x": 1}, {"x": "secret"}, {"x": "private"}), redact=True)
        self.assertNotIn("secret", json.dumps(out))
        self.assertNotIn("private", json.dumps(out))
        self.assertIsNone(merge(cfg({}, {}, {}), redact=True)["snapshot"])

    def test_stale(self):
        req = cfg({"x": 1}, {"x": 2}, {"x": 3})
        tok = merge(req)["token"]
        req["right"]["facts"]["m"]["x"] = 4
        with self.assertRaises(ValueError):
            merge(req, dict(token=tok, choices={"/facts/m/x": "right"}))

    def test_unknown_path(self):
        req = cfg({}, None, None)
        with self.assertRaises(ValueError):
            merge(req, dict(token=merge(req)["token"], choices={"no": "left"}))

    def test_partial(self):
        req = cfg({"a": 0, "b": 0}, {"a": 1, "b": 2}, {"a": 3, "b": 3})
        partial = merge(
            req, dict(token=merge(req)["token"], choices={"/facts/m/a": "base"})
        )
        self.assertIsNone(partial["snapshot"])
        self.assertEqual(len(partial["conflicts"]), 1)

    def test_namespace(self):
        req = cfg({}, None, {})
        req["right"]["scope"] = "other"
        with self.assertRaises(ValueError):
            merge(req)

    def test_escape(self):
        req = cfg({}, {"a/~": 1}, {"a/~": 2})
        self.assertEqual(merge(req)["conflicts"][0]["path"], "/facts/m/a~1~0")

    def test_overlapping_policies(self):
        with self.assertRaises(ValueError):
            merge(cfg({}, None, None, atomic=["/a"], sets=["/a/b"]))

    def test_duplicate_keys(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "bad.json"
            path.write_text('{"a":1,"a":2}')
            with self.assertRaises(ValueError):
                load(str(path))

    def test_random_symmetry(self):
        rng = random.Random(85)
        for _ in range(160):
            a, b, c = [
                {
                    str(i): rng.choice([None, 0, True, "y"])
                    for i in range(6)
                    if rng.random() < 0.8
                }
                for _ in range(3)
            ]
            x = merge(cfg(a, b, c))
            y = merge(cfg(a, c, b))
            self.assertEqual(x["snapshot"], y["snapshot"])
            self.assertEqual(
                [r["path"] for r in x["conflicts"]], [r["path"] for r in y["conflicts"]]
            )
            self.assertEqual(merge(cfg(a, b, a))["snapshot"], snapshot(b))

    def test_exit_code(self):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main(["example-conflict.json"]), 1)
            self.assertEqual(main(["example.json"]), 0)
