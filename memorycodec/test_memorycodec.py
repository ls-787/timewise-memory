import io
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from memorycodec import digest, encoded, facet, main, pack, read, reconcile, unpack

HERE = Path(__file__).parent


class Transport(TestCase):
    def setUp(self):
        self.a = read(str(HERE / "example.json"))
        self.fields = read(str(HERE / "example-fields.json"))
        self.bundle = pack(self.a, self.fields)

    def test_inline(self):
        self.assertEqual(self.bundle["sidecar"], {})
        self.assertEqual(
            sorted(map(encoded, unpack(self.bundle))), sorted(map(encoded, self.a))
        )
        self.assertEqual(self.bundle["rows"][1]["metadata"]["f_status"], facet())
        self.assertEqual(self.bundle["rows"][1]["metadata"]["f_language"], facet(None))

    def test_identity(self):
        keys = [r["id"] for r in self.bundle["rows"]]
        self.assertNotEqual(*keys)
        self.assertEqual(self.bundle["root"], pack(self.a[::-1], self.fields)["root"])
        self.a[0]["value"]["state"] = False
        revised = pack(self.a, self.fields)
        self.assertEqual(keys, [r["id"] for r in revised["rows"]])
        self.assertNotEqual(revised["root"], self.bundle["root"])

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            pack([self.a[0]] * 2, self.fields)
        with self.assertRaises(ValueError):
            reconcile(self.bundle, self.bundle["rows"] * 2)

    def test_spill(self):
        b = pack(self.a, self.fields, 400)
        self.assertEqual(len(b["sidecar"]), 2)
        self.assertTrue(all(len(encoded(r["metadata"])) <= 400 for r in b["rows"]))
        before = encoded(b)
        self.a[0]["value"]["state"] = 42
        self.assertEqual(encoded(b), before)
        b["sidecar"].popitem()
        with self.assertRaises(ValueError):
            unpack(b)

    def test_maximum_boundary(self):
        length = len(encoded(pack(self.a[:1], self.fields)["rows"][0]["metadata"]))
        self.assertFalse(pack(self.a[:1], self.fields, length)["sidecar"])
        self.assertTrue(pack(self.a[:1], self.fields, length - 1)["sidecar"])
        with self.assertRaises(ValueError):
            pack(self.a, self.fields, 2)

    def test_orphan(self):
        self.bundle["sidecar"]["a"] = {}
        with self.assertRaises(ValueError):
            unpack(self.bundle)

    def test_repack(self):
        b = pack(unpack(self.bundle), dict(state="/state"), 500)
        self.assertEqual(unpack(b), unpack(self.bundle))
        self.assertNotEqual(b["root"], self.bundle["root"])

    def test_projection_typing(self):
        self.assertEqual(
            len(
                {facet(), *[facet(v) for v in ["m", 1, 1.0, "1", True, None, False, 0, ""]]}
            ),
            10,
        )
        for v in ([], {}, float("nan")):
            with self.assertRaises(ValueError):
                facet(v)

    def test_escaped_and_array(self):
        self.a[0]["value"]["a/b~"] = [{"": "value"}]
        m = pack(self.a, dict(x="/a~1b~0/0/", y="/a~1b~0/01/"))["rows"][0]["metadata"]
        self.assertEqual(m["f_x"], facet("value"))
        self.assertEqual(m["f_y"], facet())

    def test_bad_pointers(self):
        for fields in (
            {"A": "/valid"},
            {"a": "invalid"},
            {"a": "/~"},
            {"a": "/detail/likes"},
            {"a": "/detail"},
        ):
            with self.assertRaises(ValueError):
                pack(self.a, fields)

    def test_identity_and_clock(self):
        for args in (
            dict(namespace=[]),
            dict(key=""),
            dict(namespace="abc"),
            dict(value=[]),
            dict(updated_at="2026-02-01T00:00:00Z"),
            dict(created_at="2026-02-01"),
        ):
            with self.assertRaises(ValueError):
                pack([{**self.a[0], **args}], {})
        v = dict(
            self.a[0],
            updated_at="2026-02-01T09:00:01-01:00",
            future_field={"ids": [0.0, 1e-8, -0.0]},
        )
        self.assertEqual(encoded(unpack(pack([v], {}))[0]), encoded(v))

    def test_diff(self):
        observed = deepcopy(self.bundle["rows"])
        dropped = observed.pop()["id"]
        observed[0]["metadata"]["f_language"] = facet("new")
        observed.append(dict(id="other", metadata=None))
        self.assertEqual(
            reconcile(self.bundle, observed),
            dict(missing=[dropped], extra=["other"], changed=[observed[0]["id"]]),
        )
        with self.assertRaises(ValueError):
            unpack(dict(self.bundle, rows=observed))

    def test_recomputed_outer_digest(self):
        row = self.bundle["rows"][0]
        row["metadata"]["f_language"] = facet("wrong")
        self.bundle["manifest"]["signatures"][row["id"]] = digest(row["metadata"])
        self.bundle["root"] = digest(self.bundle["manifest"])
        with self.assertRaisesRegex(ValueError, "noncanonical"):
            unpack(self.bundle)

    def test_stale_root(self):
        with self.assertRaises(ValueError):
            unpack(self.bundle, "stale")
        self.bundle["manifest"]["schema"]["limit"] += 1
        with self.assertRaises(ValueError):
            unpack(self.bundle)

    def test_json_only(self):
        for v in ({1: 1}, (1, 2), float("inf")):
            with self.assertRaises(ValueError):
                pack([dict(self.a[0], other=v)], {})
        with TemporaryDirectory() as td:
            p = Path(td) / "dup"
            p.write_text('{"a":{"x":1,"x":2}}')
            with self.assertRaises(ValueError):
                read(str(p))

    def test_empty(self):
        self.assertEqual(unpack(pack([], {})), [])

    def test_cli(self):
        with (
            TemporaryDirectory() as d,
            redirect_stderr(io.StringIO()),
            redirect_stdout(io.StringIO()) as output,
        ):
            self.assertEqual(
                main(
                    [
                        "pack",
                        str(HERE / "example.json"),
                        "--fields",
                        str(HERE / "example-fields.json"),
                    ]
                ),
                0,
            )
            x = Path(d) / "bundle"
            x.write_text(output.getvalue())
            self.assertEqual(main(["unpack", str(x)]), 0)
            self.assertEqual(main(["repack", str(x), "--limit", "500"]), 0)
            rows = Path(d) / "empty"
            rows.write_text("[]")
            self.assertEqual(main(["reconcile", str(x), "--rows", str(rows)]), 1)
            with self.assertRaises(SystemExit):
                main(["unpack", str(x), "--root", "bad"])


class MissingMetadata(TestCase):
    def test_null_means_lost_while_malformed_is_error(self):
        batch = pack(read(str(HERE / "example.json")), {})
        observed = deepcopy(batch["rows"])
        observed[0]["metadata"] = None
        self.assertEqual(reconcile(batch, observed)["changed"], [observed[0]["id"]])
        with (
            TemporaryDirectory() as d,
            redirect_stderr(io.StringIO()),
            redirect_stdout(io.StringIO()),
        ):
            p = Path(d) / "snapshot"
            p.write_text(encoded(batch))
            r = Path(d) / "rows"
            r.write_text(encoded(observed))
            self.assertEqual(main(["reconcile", str(p), "--rows", str(r)]), 1)
            observed[0]["metadata"] = []
            r.write_text(encoded(observed))
            with self.assertRaises(SystemExit) as caught:
                main(["reconcile", str(p), "--rows", str(r)])
            self.assertEqual(caught.exception.code, 2)
