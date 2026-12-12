import io
import unittest
from contextlib import redirect_stdout

from forgetplan import explain, main, plan, read, verify


def node(k, *args):
    return dict(id=k, store="facts", rev="1", **({"recipes": list(args)} if args else {}))


def graph(*nodes):
    return dict(scope="one", forget=["a"], nodes=[node("a"), *nodes])


class Provenance(unittest.TestCase):
    def setUp(self):
        self.example = read("example.json")
        self.receipts = read("example-receipts.json")

    def test_remove_sole_source(self):
        r = plan(graph(node("b", ["a"])))
        self.assertEqual(r["summary"]["remove"], 2)

    def test_rebuild_shared(self):
        r = plan(graph(node("b"), node("c", ["a"], ["b"])))
        self.assertEqual(r["summary"]["rebuild"], 1)
        self.assertEqual(r["work"][-1]["inputs"], ["b"])

    def test_and_clause(self):
        r = plan(graph(node("b"), node("c", ["a", "b"])))
        self.assertEqual(r["summary"]["remove"], 2)

    def test_multiple_targets(self):
        g = graph(node("b"), node("c", ["a"], ["b"]))
        g["forget"].append("b")
        self.assertEqual(plan(g)["summary"]["remove"], 3)

    def test_grounded_cycle_loses_anchor(self):
        r = plan(graph(node("b", ["a"], ["c"]), node("c", ["b"])))
        self.assertEqual(r["summary"]["remove"], 3)

    def test_cycle_keeps_alternative(self):
        r = plan(graph(node("b", ["a"], ["c"]), node("c", ["b"], ["d"]), node("d")))
        self.assertEqual([t["id"] for t in r["work"]], ["a", "c", "b"])

    def test_orphan_cycle(self):
        with self.assertRaises(ValueError):
            plan(graph(node("b", ["c"]), node("c", ["b"])))

    def test_unknown_reference(self):
        with self.assertRaises(ValueError):
            plan(graph(node("b", ["x"])))

    def test_duplicates(self):
        with self.assertRaises(ValueError):
            plan(graph(node("a")))
        with self.assertRaises(ValueError):
            plan(graph(node("b", ["a", "a"])))

    def test_derived_target(self):
        with self.assertRaises(ValueError):
            plan({**graph(node("b", ["a"])), "forget": ["b"]})

    def test_recipe_order_invariance(self):
        report = plan(self.example)
        self.example["nodes"].reverse()
        for v in self.example["nodes"]:
            v.get("recipes", []).reverse()
        self.assertEqual(plan(self.example), report)

    def test_witness(self):
        r = plan(self.example)
        self.assertEqual(
            explain(r, "profile-vector"), ["chat-1", "desk", "profile", "profile-vector"]
        )
        with self.assertRaises(ValueError):
            explain(r, "chat-2")

    def test_long_chain(self):
        g = graph(*(node(str(i), [str(i - 1) if i else "a"]) for i in range(2100)))
        self.assertEqual(len(explain(plan(g), "2099")), 2101)

    def test_verify_arbitrary_order(self):
        self.receipts["results"].reverse()
        self.assertTrue(verify(self.example, self.receipts)["consistent"])

    def test_stale_revision(self):
        self.example["nodes"][1]["rev"] = "changed"
        with self.assertRaises(ValueError):
            verify(self.example, self.receipts)

    def test_duplicate_receipt(self):
        self.receipts["results"] *= 2
        with self.assertRaises(ValueError):
            verify(self.example, self.receipts)

    def test_wrong_parent(self):
        self.receipts["results"][-2]["inputs"]["desk"] = "stale"
        problems = verify(self.example, self.receipts)["problems"]
        self.assertEqual(
            [x["reason"] for x in problems], ["wrong_inputs", "unverified_dependency"]
        )

    def test_missing_receipt(self):
        self.receipts["results"].pop(0)
        self.assertFalse(verify(self.example, self.receipts)["consistent"])

    def test_no_new_version(self):
        record = self.receipts["results"][-1]
        record["new"] = record["old"]
        self.assertEqual(
            verify(self.example, self.receipts)["problems"][0]["reason"],
            "missing_new_revision",
        )

    def test_cli(self):
        with redirect_stdout(io.StringIO()) as f:
            self.assertEqual(main(["example.json", "--verify", "example-receipts.json"]), 0)
            self.assertIn("true", f.getvalue())


class DuplicateJSON(unittest.TestCase):
    def test_reused_input_both_orders_and_same_value(self):
        import tempfile
        from contextlib import redirect_stderr
        from pathlib import Path

        doc = Path("example-receipts.json").read_text()
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "results.json"
            for a, b in [("c", "c2"), ("c2", "c"), ("c2", "c2")]:
                changed = doc.replace('"desk": "c2"', f'"desk": "{a}", "desk": "{b}"')
                self.assertNotEqual(changed, doc)
                f.write_text(changed)
                with (
                    self.subTest(a=a, b=b),
                    redirect_stdout(io.StringIO()),
                    redirect_stderr(io.StringIO()) as error,
                ):
                    with self.assertRaises(SystemExit) as exc:
                        main(["example.json", "--verify", str(f)])
                    self.assertEqual(exc.exception.code, 2)
                    self.assertIn("duplicate JSON", error.getvalue())

    def test_duplicate_normalized_keys_in_graph(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "data.json"
            f.write_text('{"scope":"a","scop\\u0065":"b"}')
            with self.assertRaisesRegex(ValueError, "duplicate JSON"):
                read(str(f))
