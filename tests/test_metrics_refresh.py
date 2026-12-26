import copy
import datetime as dt
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from scripts import update_metrics as metrics


class MetricsRefreshTests(unittest.TestCase):
    def setUp(self):
        self.old = {"scholar": {
            "updated": "2026-11-04", "fetched_at": "2026-11-04T00:00:00+00:00",
            "citations": 4890, "h_index": 32, "profile_id": "profile",
        }}
        self.data = {"papers": [{"id": "paper", "title": "Paper", "cites": 80, "year": 2026}],
                     "stats": [5000, 4900, 33, 32, 58, 57], "source": "scholar.google.com"}

    def test_blocked_request_keeps_last_successful_snapshot(self):
        before = copy.deepcopy(self.old)
        with patch.object(metrics, "fetch_scholar_direct", side_effect=metrics.Blocked("HTTP 403")), \
                patch.dict(os.environ, {"SERPAPI_KEY": ""}):
            ok, message = metrics.update_scholar(self.old, "profile")
        self.assertFalse(ok)
        self.assertIn("HTTP 403", message)
        self.assertEqual(before, self.old)

    def test_incomplete_statistics_cannot_overwrite_existing_metrics(self):
        for stats in ([5000], [0, 0, 0, 0, 0, 0], [1000, 900, 1, 1, 1, 1]):
            with self.subTest(stats=stats), patch.object(
                    metrics, "fetch_scholar_direct", return_value={**self.data, "stats": stats}):
                before = copy.deepcopy(self.old)
                self.assertFalse(metrics.update_scholar(self.old, "profile")[0])
                self.assertEqual(before, self.old)

    def test_identical_counts_still_record_the_successful_read_time(self):
        with patch.object(metrics, "fetch_scholar_direct", return_value=self.data), \
                patch.object(metrics, "now_iso", return_value="2026-12-25T00:00:00+00:00"):
            self.assertTrue(metrics.update_scholar(self.old, "profile")[0])
        with patch.object(metrics, "fetch_scholar_direct", return_value=self.data), \
                patch.object(metrics, "now_iso", return_value="2026-12-26T00:00:00+00:00"):
            self.assertTrue(metrics.update_scholar(self.old, "profile")[0])
        self.assertEqual(self.old["scholar"]["fetched_at"], "2026-12-26T00:00:00+00:00")

    def test_failed_backup_does_not_leak_api_key_in_summary(self):
        with patch.object(metrics, "fetch_scholar_direct", side_effect=metrics.Blocked("HTTP 403")), \
                patch.object(metrics, "fetch_scholar_serpapi", side_effect=RuntimeError(
                    "401 for https://serpapi.com/search.json?api_key=private-test-value&num=100")), \
                patch.dict(os.environ, {"SERPAPI_KEY": "private-test-value"}):
            ok, message = metrics.update_scholar(self.old, "profile")
        self.assertFalse(ok)
        self.assertNotIn("private-test-value", message)
        self.assertIn("[redacted]", message)

    def test_freshness_rejects_old_missing_naive_and_future_times(self):
        at = dt.datetime(2026, 12, 26, tzinfo=dt.timezone.utc)
        for stamp in (None, "invalid", "2026-12-25T00:00:00", "2026-11-04T00:00:00Z",
                      "2027-01-01T00:00:00Z"):
            self.assertFalse(metrics.scholar_is_fresh({"scholar": {"fetched_at": stamp}}, at=at))
        self.assertTrue(metrics.scholar_is_fresh(
            {"scholar": {"fetched_at": "2026-12-25T00:00:00Z"}}, at=at))

    def test_ci_fails_for_stale_cache_but_accepts_fresh_local_cache(self):
        for fresh in (False, True):
            with self.subTest(fresh=fresh), \
                    patch.object(metrics, "load_json", return_value=copy.deepcopy(self.old)), \
                    patch.object(metrics, "METRICS", Path("unused-metrics.json")), \
                    patch.object(metrics.yaml, "safe_load", return_value={"scholar_id": "profile"}), \
                    patch.object(metrics, "update_scholar", return_value=(False, "HTTP 403")), \
                    patch.object(metrics, "scholar_is_fresh", return_value=fresh), \
                    patch("sys.argv", ["update_metrics.py", "--only", "scholar"]), \
                    patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": "", "GITHUB_ACTIONS": "false"}):
                self.assertEqual(metrics.main(), 0 if fresh else 1)


if __name__ == "__main__":
    unittest.main()
