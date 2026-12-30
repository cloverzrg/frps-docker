"""Offline tests; no GitHub credentials or network calls are required."""

import io
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import sync_release as sync


def release(tag="v0.73.0", draft=False, prerelease=False):
    return {"tag_name": tag, "draft": draft, "prerelease": prerelease}


class VersionTests(unittest.TestCase):
    def test_release_api_uses_token_when_available(self):
        with patch.dict(os.environ, {"RELEASE_SYNC_TOKEN": "fake-test-token"}), \
                patch.object(sync, "urlopen", return_value=io.BytesIO(b'{"tag_name":"v0.73.0"}')) as urlopen:
            self.assertEqual(sync.fetch_release()["tag_name"], "v0.73.0")
            request = urlopen.call_args.args[0]
            self.assertEqual(request.full_url, sync.RELEASE_API)
            self.assertEqual(request.unredirected_hdrs["Authorization"], "Bearer fake-test-token")
            self.assertNotIn("Authorization", request.headers)

    def test_release_api_dry_run_needs_no_token(self):
        with patch.dict(os.environ, {}, clear=True), \
                patch.object(sync, "urlopen", return_value=io.BytesIO(b'{"tag_name":"v0.73.0"}')) as urlopen:
            sync.fetch_release()
            self.assertFalse(urlopen.call_args.args[0].has_header("Authorization"))

    def test_valid_release(self):
        self.assertEqual(sync.release_version(release()), "0.73.0")

    def test_draft_and_prerelease(self):
        self.assertIsNone(sync.release_version(release(draft=True)))
        self.assertIsNone(sync.release_version(release("v0.74.0-rc.1", prerelease=True)))

    def test_missing_status_and_nonstandard_tags(self):
        for data in ({"tag_name": "v0.73.0"}, [], release("0.73.0"),
                     release("v0.73.0-rc.1"), release("v00.73.0"),
                     release("v1.0.0\n"), release("v1.0.0; echo unexpected")):
            with self.subTest(data=data), self.assertRaises(ValueError):
                sync.release_version(data)

    def test_numeric_comparison(self):
        refs = {"refs/tags/0.9.0": "sha", "refs/tags/0.9.1-rc.1": "sha",
                "refs/tags/custom": "sha"}
        self.assertTrue(sync.needs_tag("0.10.0", refs))
        self.assertFalse(sync.needs_tag("0.9.0", refs))
        self.assertFalse(sync.needs_tag("0.8.10", refs))

    def test_wrong_context_rejected_before_network(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(sync, "fetch_release") as fetch:
            with self.assertRaises(ValueError):
                sync.sync(push=True)
            fetch.assert_not_called()

    def test_api_failure_does_not_push(self):
        with patch.dict(os.environ, {"DRONE_REPO": sync.REPO,
                                    "DRONE_BUILD_EVENT": "cron",
                                    "DRONE_COMMIT_REF": sync.MASTER}), \
                patch.object(sync, "fetch_release", side_effect=OSError("network")), \
                patch.object(sync, "push_tag") as push:
            with self.assertRaises(OSError):
                sync.sync(push=True)
            push.assert_not_called()

    def test_missing_token_does_not_push(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(sync, "git") as git:
            with self.assertRaises(ValueError):
                sync.push_tag("0.73.0", "sha")
            git.assert_not_called()


class GitIntegrationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        cwd = os.getcwd()
        self.addCleanup(os.chdir, cwd)
        root = Path(temp.name)
        bare = root / "remote.git"
        work = root / "work"
        work.mkdir()
        subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True)
        os.chdir(work)
        sync.git("init", "-q", "-b", "master")
        sync.git("config", "user.name", "Offline Test")
        sync.git("config", "user.email", "test@example.invalid")
        sync.git("commit", "--allow-empty", "-qm", "base")
        self.sha = sync.git("rev-parse", "HEAD")
        sync.git("push", str(bare), "HEAD:refs/heads/master", "HEAD:refs/tags/0.72.0")
        self.enterContext(patch.object(sync, "REMOTE", str(bare)))
        self.context = {"DRONE_REPO": sync.REPO, "DRONE_BUILD_EVENT": "cron",
                        "DRONE_COMMIT_REF": sync.MASTER, "RELEASE_SYNC_TOKEN": "fake-test-token"}
        self.enterContext(patch.dict(os.environ, self.context))
        self.api = self.enterContext(patch.object(sync, "fetch_release", return_value=release()))

    def test_dry_run_and_actual_push_then_idempotent(self):
        sync.sync()
        self.assertNotIn("refs/tags/0.73.0", sync.remote_refs())
        sync.sync(push=True)
        self.assertEqual(sync.remote_refs()["refs/tags/0.73.0"], self.sha)
        with patch.object(sync, "push_tag") as push:
            sync.sync(push=True)
            push.assert_not_called()

    def test_skip_downgrade(self):
        self.api.return_value = release("v0.71.1")
        sync.sync(push=True)
        self.assertNotIn("refs/tags/0.71.1", sync.remote_refs())

    def test_skip_prerelease(self):
        self.api.return_value = release("v0.74.0-rc.1", prerelease=True)
        sync.sync(push=True)
        self.assertNotIn("refs/tags/0.74.0-rc.1", sync.remote_refs())

    def test_checkout_differs_from_remote_master(self):
        sync.git("commit", "--allow-empty", "-qm", "unpublished")
        with self.assertRaisesRegex(ValueError, "Master advanced"):
            sync.sync(push=True)
        self.assertNotIn("refs/tags/0.73.0", sync.remote_refs())

    def test_no_force_push_on_existing_tag(self):
        sync.git("commit", "--allow-empty", "-qm", "different commit")
        newer = sync.git("rev-parse", "HEAD")
        with self.assertRaises(subprocess.CalledProcessError):
            sync.push_tag("0.72.0", newer)
        self.assertEqual(sync.remote_refs()["refs/tags/0.72.0"], self.sha)


if __name__ == "__main__":
    unittest.main()
