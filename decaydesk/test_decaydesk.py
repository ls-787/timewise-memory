import io
import json
import random
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from decaydesk import compare, main, replay, split_batch

HERE = Path(__file__).parent
item = dict(scope="people", key="a")
put = dict(op="put", at=0, bytes=12, ttl=5, **item)


def get(t, refresh=True):
    return dict(op="get", at=t, items=[dict(**item, refresh=refresh)])


def trace(*events):
    return dict(until=20, sweep=5, events=[put, *events])


class Expiry(unittest.TestCase):
    def test_equal_to_deadline(self):
        r = replay(trace(get(5), get(9), get(10)))
        self.assertEqual(
            [x["status"] for x in r["reads"]], ["blocked", "blocked", "absent"]
        )
        self.assertEqual(r["metrics"]["expired_byte_ticks"], 60)
        self.assertEqual(r["metrics"]["resident_byte_ticks"], 120)

    def test_late_revival(self):
        r = replay(trace(get(9), get(13, False), get(14, False)), visibility="deferred")
        self.assertEqual([x["status"] for x in r["reads"]], ["stale", "fresh", "stale"])
        self.assertEqual(r["metrics"]["revivals"], 1)
        self.assertEqual(r["metrics"]["expired_byte_ticks"], 60)

    def test_hard_limit(self):
        r = replay(trace(get(4), get(6), get(7)), max_age=6, visibility="deferred")
        self.assertEqual([v["after"] for v in r["reads"]], [6, 6, 6])
        self.assertEqual(r["metrics"]["hits"], 1)
        self.assertEqual(r["metrics"]["evictions"], 1)

    def test_shorter_than_ttl(self):
        self.assertEqual(replay(trace(get(2)), max_age=1)["reads"][0]["status"], "blocked")

    def test_extends_only_on_request(self):
        self.assertEqual(replay(trace(get(2, False), get(4)))["metrics"]["extensions"], 1)
        self.assertEqual(replay(trace(get(0), get(0)))["metrics"]["extensions"], 0)
        self.assertEqual(
            replay(trace(get(2), get(3)), refresh="fixed")["metrics"]["extensions"], 0
        )

    def test_drop(self):
        r = replay(trace(dict(op="drop", at=6, **item), get(6)))
        self.assertEqual(r["metrics"]["resident_byte_ticks"], 72)
        self.assertEqual(r["metrics"]["expired_byte_ticks"], 12)
        self.assertEqual(r["metrics"]["evictions"], 0)
        self.assertEqual(r["reads"][0]["status"], "absent")

    def test_overwrite(self):
        r = replay(trace(dict(put, bytes=2, at=3, ttl=25)))
        self.assertEqual(r["metrics"]["resident_at_end"], 1)
        self.assertEqual(r["metrics"]["resident_byte_ticks"], 12 * 3 + 2 * 17)

    def test_period(self):
        r = replay(trace(get(6)), sweep=3)
        self.assertEqual(r["metrics"]["expired_byte_ticks"], 12)
        self.assertEqual(r["reads"][0]["status"], "absent")

    def test_minimum_partition(self):
        records = [
            dict(scope=s, key=str(i), refresh=b)
            for i, (s, b) in enumerate(
                [("x", True), ("y", False), ("x", False), ("y", True), ("y", True)]
            )
        ]
        self.assertEqual(split_batch(records[:2]), [[0, 1]])
        self.assertEqual(split_batch(records), [[0, 1], [2, 3, 4]])

    def test_missing_item_still_drives_batch(self):
        batch = get(2, False)
        batch["items"].append(dict(scope="people", key="unknown", refresh=True))
        d = trace(batch, get(6))
        self.assertEqual(
            replay(d, refresh="namespace")["metrics"]["unintended_extensions"], 1
        )
        self.assertEqual(replay(d)["metrics"]["hits"], 1)
        batch["items"][1]["scope"] = "other"
        self.assertEqual(
            replay(d, refresh="namespace")["metrics"]["unintended_extensions"], 0
        )

    def test_compare(self):
        r = compare(json.loads((HERE / "example.json").read_text()), 10)
        self.assertEqual(r["policies"]["batched"]["unintended_extensions"], 5)
        self.assertEqual(r["delta"]["strict_minus_split"]["stale_hits"], -1)
        self.assertLess(r["delta"]["capped_minus_strict"]["hits"], 0)
        self.assertGreater(r["policies"]["split"]["expired_byte_ticks"], 0)

    def test_invalid_times(self):
        for data in (
            trace(get(21)),
            trace(get(5), get(4)),
            trace(dict(put, ttl=0)),
            trace(dict(put, bytes=-1)),
            trace(get(True)),
            trace(dict(put, scope="")),
            trace(dict(put, extra=2)),
            trace({"op": "read", "at": 0}),
        ):
            with self.assertRaises(ValueError):
                replay(data)

    def test_invalid_batches(self):
        v = get(0)["items"][0]
        for batch in ([], [v, v], [dict(v, refresh=1)], [dict(v, ttl=4)], [{}]):
            with self.assertRaises(ValueError):
                split_batch(batch)

    def test_bad_settings(self):
        for cfg in (
            dict(max_age=0),
            dict(sweep=0),
            dict(visibility="all"),
            dict(refresh=True),
        ):
            with self.assertRaises(ValueError):
                replay(trace(), **cfg)

    def test_sparse(self):
        d = dict(trace(), until=10**18)
        self.assertEqual(replay(d, details=False)["metrics"]["evictions"], 1)
        t = replay(dict(d, until=0))
        self.assertEqual(t["metrics"]["resident_byte_ticks"], 0)

    def test_compare_to_clock_loop(self):
        r = random.Random(192)
        for _ in range(150):
            period = r.randrange(1, 10)
            deadline = 5
            present = True
            deferred = r.choice([True, False])
            resident = expired = hits = 0
            events = []
            for t in range(20):
                if t % period == 0 and t > deadline:
                    present = False
                if r.random() < 0.45:
                    renew = r.random() < 0.45
                    events.append(get(t, renew))
                    if present and (deferred or t < deadline):
                        hits += 1
                        if renew:
                            deadline = t + 5
                resident += 12 * present
                expired += 12 * (present and t >= deadline)
            got = replay(
                trace(*events),
                sweep=period,
                visibility="deferred" if deferred else "strict",
            )["metrics"]
            self.assertEqual(
                [hits, resident, expired],
                [got[k] for k in ["hits", "resident_byte_ticks", "expired_byte_ticks"]],
            )

    def test_command(self):
        file = str(HERE / "example.json")
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(main([file, "--compare"]), 0)
            self.assertEqual(main([file, "--max-age", "4", "--summary"]), 0)
            with self.assertRaises(SystemExit):
                main([file, "--sweep", "0"])
