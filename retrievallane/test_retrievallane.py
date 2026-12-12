from __future__ import annotations

import io
import json
import random
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import TestCase

from retrievallane import (
    DENY_MARKER,
    MAX_TIME,
    audit,
    context,
    main,
    payload,
    qdrant_filter,
)

HERE = Path(__file__).parent


class Retrieval(TestCase):
    def setUp(self):
        self.data = json.loads((HERE / "example.json").read_text())
        self.c = self.data["request"]
        self.p = self.data["ranked"][1]

    def one(self, **changes):
        return audit({"request": self.c, "ranked": [{**self.p, **changes}], "k": 2})

    def test_example_and_depth(self):
        x = audit(self.data)
        self.assertEqual(x["top"], ["work", "current"])
        self.assertEqual(x["post_filter"], ["work"])
        self.assertEqual(x["required_depth"], 4)
        self.assertEqual(x["missed_after_limit"], ["current"])
        self.assertTrue(x["exact"])
        self.assertEqual(x["hits"], 2)
        self.assertEqual(x["failures"], dict(expired=1, denied=1))

    def test_matrix(self):
        self.assertEqual(
            self.one(
                tenant="B",
                project="p",
                session="s8",
                agent="x",
                allow=[],
                deny=["all"],
                live=False,
            )["failures"],
            {
                x: 1
                for x in "tenant project session agent not_granted denied inactive".split()
            },
        )

    def test_deny_all_and_personal(self):
        for deny in (["all"], ["user:mira"], ["team:ops"]):
            self.assertEqual(self.one(deny=deny)["top"], [])
        self.assertEqual(self.one(deny=["user:ops"], allow=["team:ops"])["visible"], 1)

    def test_time_edges(self):
        self.assertEqual(self.one(since=8)["top"], ["work"])
        self.assertEqual(self.one(since=9)["failures"], {"future": 1})
        self.assertEqual(self.one(until=8)["failures"], {"expired": 1})
        self.c["at"] = MAX_TIME - 1
        self.assertEqual(self.one()["visible"], 1)
        self.c["at"] += 1
        with self.assertRaises(ValueError):
            context(self.c)

    def test_epoch(self):
        self.c["at"] = 0
        self.assertEqual(self.one(since=0, until=1)["visible"], 1)

    def test_lack_of_supply(self):
        self.assertIsNone(self.one()["required_depth"])
        self.assertIsNone(self.one()["exact"])
        self.assertEqual(audit(dict(request=self.c, ranked=[], k=1))["visible"], 0)

    def test_bad_results(self):
        x = audit(dict(self.data, returned=["private", "stale", "stale", "other", "work"]))
        self.assertFalse(x["exact"])
        self.assertEqual(x["hits"], 1)
        self.assertEqual(
            [r["reasons"] for r in x["returned_issues"]],
            [
                ["denied"],
                ["expired"],
                ["expired", "duplicate", "over_limit"],
                ["unknown", "over_limit"],
                ["over_limit"],
            ],
        )

    def test_order_mismatch(self):
        x = audit(dict(self.data, returned=["current", "work"]))
        self.assertFalse(x["exact"])
        self.assertFalse(x["returned_issues"])
        self.assertEqual(x["hits"], 2)

    def test_invalid_fields(self):
        for raw in (
            {"allow": ["group:x"]},
            {"allow": ["team:*"]},
            {"deny": ["user:"]},
            {"live": 1},
            {"allow": "all"},
            {"since": False},
            {"since": -1},
            {"since": 9, "until": 9},
            {"until": 1.0},
            {"blocked": False},
            {"project": "*"},
            {"id": " a"},
        ):
            with self.assertRaises(ValueError):
                self.one(**raw)
        with self.assertRaises(ValueError):
            payload({k: v for k, v in self.p.items() if k != "deny"})

    def test_irregular_audit(self):
        for changes in (
            {"ranked": [self.p, self.p]},
            {"ranked": [None]},
            {"extra": 1},
            {"k": 0},
            {"depth": -1},
            {"k": True},
            {"returned": "work"},
            {"returned": [{}]},
        ):
            with self.assertRaises(ValueError):
                audit({**self.data, **changes})

    def test_requests(self):
        for changes in (
            {"agent": "*"},
            {"teams": False},
            {"teams": ["*"]},
            {"session": ""},
            {"at": 0.2},
            {"allow": ["all"]},
        ):
            with self.assertRaises(ValueError):
                qdrant_filter({**self.c, **changes})

    def test_hash_insensitive_to_team_order(self):
        self.c["teams"] = ["a", "b", "a"]
        a = self.one()["context_hash"]
        self.c["teams"] = ["b", "a"]
        self.assertEqual(a, self.one()["context_hash"])
        self.c["at"] += 1
        self.assertNotEqual(a, self.one()["context_hash"])

    def test_compiler(self):
        f = qdrant_filter(self.c)
        must = {x["key"]: x for x in f["must"]}
        self.assertEqual(must["deny"]["match"]["value"], DENY_MARKER)
        self.assertEqual(must["until"]["range"], {"gt": 8})
        self.assertEqual(must["allow"]["match"], f["must_not"][0]["match"])
        self.assertEqual(payload(self.p)["deny"], [DENY_MARKER])
        self.assertEqual(self.p["deny"], [])
        self.assertEqual(payload(self.p)["until"], MAX_TIME)

    def test_marker_is_reserved(self):
        with self.assertRaises(ValueError):
            self.one(deny=[DENY_MARKER])

    def test_sufficient_depth(self):
        r = random.Random(83)
        for _ in range(100):
            keys = [dict(self.p, id=str(i), live=r.random() > 0.55) for i in range(60)]
            k = r.randrange(1, 10)
            ids = [x["id"] for x in keys if x["live"]][:k]
            for d in (0, 10, 40, 60):
                got = audit(dict(request=self.c, ranked=keys, k=k, depth=d))
                self.assertEqual(got["top"], ids)
                self.assertEqual(got["missed_after_limit"], [x for x in ids if int(x) >= d])
                if len(ids) == k:
                    self.assertEqual(got["required_depth"], 1 + int(ids[-1]))

    def test_cli(self):
        f = str(HERE / "example.json")
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(main([f]), 0)
            self.assertEqual(main([f, "--strict"]), 1)
            self.assertEqual(main([str(HERE / "example-request.json"), "--filter"]), 0)
            with self.assertRaises(SystemExit) as err:
                main([f, "--filter"])
            self.assertEqual(err.exception.code, 2)


class ReportGate(TestCase):
    def test_distinguish_observation_from_simulation(self):
        with redirect_stdout(io.StringIO()) as f:
            self.assertEqual(main([str(HERE / "example.json"), "--strict"]), 1)
        report = json.loads(f.getvalue())
        self.assertTrue(report["observed"]["exact"])
        self.assertEqual(report["simulated"]["missed_after_limit"], ["current"])
        self.assertEqual(report["exit_reasons"], ["simulated_cutoff_loss"])
