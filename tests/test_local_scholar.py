import base64
import json
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from scripts import sync_local_scholar as sync


class LocalScholarTests(unittest.TestCase):
    def setUp(self):
        self.scholar = {"fetched_at": "2026-12-26T00:00:00+00:00", "updated": "2026-12-26",
                        "citations": 5000}
        self.github = sync.GitHub.__new__(sync.GitHub)

    def test_upload_preserves_latest_stars_and_retries_conflicting_file(self):
        snapshots = [
            ("old-sha", {"github": {"stars": {"owner/repo": 1}}}),
            ("new-sha", {"github": {"stars": {"owner/repo": 2}}, "other": "keep"}),
        ]
        conflict = Mock(status_code=409)
        success = Mock(status_code=200)
        success.json.return_value = {"commit": {"sha": "saved"}}
        self.github.read_metrics = Mock(side_effect=snapshots)
        self.github.request = Mock(side_effect=[conflict, success])
        scholar, commit = self.github.upload_scholar(self.scholar)
        self.assertEqual(commit, "saved")
        self.assertEqual(scholar, self.scholar)
        uploaded = self.github.request.call_args.kwargs["json"]
        body = json.loads(base64.b64decode(uploaded["content"]))
        self.assertEqual(uploaded["sha"], "new-sha")
        self.assertEqual(body["github"]["stars"]["owner/repo"], 2)
        self.assertEqual(body["other"], "keep")

    def test_newer_remote_scholar_is_never_replaced_by_older_local_data(self):
        newer = {**self.scholar, "fetched_at": "2026-12-26T01:00:00+00:00"}
        self.github.read_metrics = Mock(return_value=("sha", {"scholar": newer}))
        self.github.request = Mock()
        self.assertEqual(self.github.upload_scholar(self.scholar), (newer, None))
        self.github.request.assert_not_called()

    def test_recent_verified_run_skips_network_and_credential_access(self):
        with patch.object(sync.metrics_tool, "load_json", return_value={"last_success_at": "recent"}), \
                patch.object(sync.metrics_tool, "scholar_is_fresh", return_value=True), \
                patch.object(sync, "GitHub") as github:
            self.assertEqual(sync.run(Path("unused-state-directory")), 0)
            github.assert_not_called()

    def test_online_verification_rejects_stale_page_then_accepts_new_count(self):
        old = Mock(status_code=200, text='<a class="profile-stats"><strong>4,890</strong></a>'
                   '<p class="data-note">updated 2026-11-04</p>')
        new = Mock(status_code=200, text='<a class="profile-stats"><strong>5,000</strong></a>'
                   '<p class="data-note">updated 2026-12-26</p>')
        session = Mock()
        session.get.side_effect = [old, new]
        with patch.object(sync.requests, "Session", return_value=session), patch.object(sync.time, "sleep"):
            sync.verify_live(self.scholar)
        self.assertEqual(session.get.call_count, 2)


if __name__ == "__main__":
    unittest.main()
