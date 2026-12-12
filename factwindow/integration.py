"""Fault injection checks for the reference comparison. Run normally and with -O."""

from __future__ import annotations

import contextlib
import io
from unittest import TestCase, main
from unittest.mock import patch

import benchmark


class Detection(TestCase):
    def test_corrupted_sql_answer_never_verifies(self):
        real = benchmark.control

        def poisoned(db, prefilter):
            output = real(db, prefilter)
            output[0].add("impossible-event")
            return output

        with (
            patch.object(benchmark, "control", poisoned),
            patch("sys.argv", ["benchmark.py", "--verify"]),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            with self.assertRaisesRegex(SystemExit, "mismatch"):
                benchmark.main()

    def test_mismatch_count_and_duplicate_import(self):
        real = benchmark.Ledger.at
        calls = []
        original = benchmark.Ledger.append

        def append(ledger, events):
            result = original(ledger, events)
            calls.append(result["duplicates"])
            return result

        def broken(ledger, *args, **kwargs):
            r = real(ledger, *args, **kwargs)
            if kwargs["effective"] == benchmark.stamp(0):
                return dict(r, claims=[{"event": "never"}])
            return r

        with (
            patch.object(benchmark.Ledger, "append", append),
            patch.object(benchmark.Ledger, "at", broken),
        ):
            result = benchmark.run()
        self.assertEqual(result["point_or_range_mismatch"], 180)
        self.assertEqual(calls, [0, result["events"]])
        self.assertEqual(result["duplicate_imports"], result["events"])


if __name__ == "__main__":
    main()
