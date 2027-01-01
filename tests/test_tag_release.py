"""Exercise tag races against disposable, file-only Git repositories and simulate GitHub."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import call, patch

action = Path(__file__).resolve().parents[1] / "actions/tag-release/record.py"
spec = importlib.util.spec_from_file_location("record", action)
record = importlib.util.module_from_spec(spec)
spec.loader.exec_module(record)
tag = "v1.2.3"
ref = "refs/tags/" + tag


class TagTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.remote = str(Path(folder.name) / "remote.git")
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(folder.name)
        env = patch.dict(os.environ, GIT_CONFIG_COUNT="0", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                         GIT_ALLOW_PROTOCOL="file", GIT_TERMINAL_PROMPT="0")
        env.start()
        self.addCleanup(env.stop)
        self.git("init", "-q", "-b", "main")
        for message in ("first", "second"):
            self.git("commit", "--allow-empty", "-qm", message)
        self.commit = self.git("rev-parse", "HEAD")
        self.git("clone", "--bare", "-q", ".", self.remote)

    def git(self, *args):
        return record.read("git", "-c", "user.name=Test", "-c", "user.email=test@example.org", *args)

    def remote_git(self, *args):
        return self.git("-C", self.remote, *args)

    def publish(self):
        record.ensure_tag(self.remote, "test", tag, self.commit)

    def test_create_then_repeat_preserves_tag_object(self):
        self.publish()
        original = self.remote_git("rev-parse", ref)
        self.assertNotEqual(original, self.commit)
        self.assertEqual(self.remote_git("rev-parse", ref + "^{}"), self.commit)
        self.publish()
        self.assertEqual(self.remote_git("rev-parse", ref), original)

    def test_existing_lightweight_tag(self):
        self.remote_git("tag", tag, self.commit)
        self.publish()
        self.assertEqual(self.remote_git("rev-parse", ref), self.commit)

    def test_wrong_checkout(self):
        with self.assertRaisesRegex(ValueError, "checkout"):
            record.ensure_tag(self.remote, "test", tag, self.git("rev-parse", "HEAD~1"))
        self.assertFalse(self.remote_git("tag", "--list"))

    def test_existing_conflict(self):
        self.remote_git("tag", "-a", tag, "HEAD~1", "-m", "different")
        with self.assertRaisesRegex(ValueError, "verified commit"):
            self.publish()
        self.assertFalse(self.git("tag", "--list"))

    def race(self, revision):
        # Insert a different annotated tag object after the initial remote read.
        original = record.tag_exists

        def check(*args):
            exists = original(*args)
            if not exists:
                self.remote_git("tag", "-a", tag, revision, "-m", "other publisher")
            return exists

        with patch.object(record, "tag_exists", side_effect=check):
            self.publish()

    def test_other_publisher_wins(self):
        self.race(self.commit)
        self.assertNotEqual(self.git("rev-parse", ref), self.remote_git("rev-parse", ref))

    def test_other_publisher_picked_different_target(self):
        with self.assertRaisesRegex(ValueError, "verified commit"):
            self.race("HEAD~1")
        self.assertEqual(self.remote_git("rev-parse", ref + "^{}"), self.git("rev-parse", "HEAD~1"))

    def test_rejected_push_without_tag(self):
        self.remote_git("config", "receive.hideRefs", "refs/tags")
        with self.assertRaises(subprocess.CalledProcessError):
            self.publish()
        self.assertFalse(self.remote_git("tag", "--list"))


class ReleaseTests(unittest.TestCase):
    repo = "test/lib"
    commit = "a" * 40
    published = dict(tag_name=tag, draft=False, prerelease=False, published_at="2026-01-01T00:00:00Z")

    def setUp(self):
        self.items = []
        self.target = self.commit
        self.creates = 0
        self.returncode = 0
        self.after_create = [self.published]
        self.stale_reads = 0
        self.tag_checks = 0
        self.sleep = self.enterContext(patch("time.sleep"))

    def read(self, *args):
        if args == ("gh", "api", "--paginate", "--slurp", f"repos/{self.repo}/releases?per_page=100"):
            if self.creates and self.stale_reads:
                self.stale_reads -= 1
                return "[[]]"
            return json.dumps([[dict(self.published, tag_name="v1.2.2")], self.items])
        self.assertEqual(args, ("gh", "api", f"repos/{self.repo}/commits/{ref}", "--jq", ".sha"))
        self.tag_checks += 1
        return self.target

    def create(self, args, **kwargs):
        self.assertEqual(args, ["gh", "release", "create", tag, "--repo", self.repo, "--verify-tag",
                                "--target", self.commit, "--generate-notes", "--title", tag])
        self.creates += 1
        self.items = self.after_create
        return subprocess.CompletedProcess(args, self.returncode)

    def publish(self):
        with patch.object(record, "read", side_effect=self.read), \
                patch.object(record.subprocess, "run", side_effect=self.create):
            record.ensure_release(self.repo, tag, self.commit)

    def test_recover_missing_notes_then_repeat(self):
        self.publish()
        self.publish()
        self.assertEqual(self.creates, 1)

    def test_release_created_concurrently(self):
        self.returncode = 1
        self.publish()
        self.assertEqual(self.creates, 1)
        self.sleep.assert_not_called()

    def test_delayed_publication_does_not_repeat_create(self):
        self.stale_reads = 2
        self.publish()
        self.assertEqual(self.creates, 1)
        self.assertEqual(self.tag_checks, 4)
        self.assertEqual(self.sleep.call_args_list, [call(1), call(2)])

    def test_concurrent_release_appears_on_last_read(self):
        self.returncode = 1
        self.stale_reads = 5
        self.publish()
        self.assertEqual(self.creates, 1)
        self.assertEqual(self.tag_checks, 7)
        self.assertEqual(self.sleep.call_count, 5)

    def test_conflicting_release_after_delay_stops_immediately(self):
        self.stale_reads = 1
        self.after_create = [dict(self.published, draft=True)]
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            self.publish()
        self.assertEqual(self.creates, 1)
        self.sleep.assert_called_once_with(1)

    def test_tag_drift_while_listing_is_stale_stops_immediately(self):
        self.stale_reads = 3
        self.sleep.side_effect = lambda _: setattr(self, "target", "b" * 40)
        with self.assertRaisesRegex(ValueError, "verified commit"):
            self.publish()
        self.assertEqual(self.creates, 1)
        self.sleep.assert_called_once_with(1)

    def test_api_failure_is_not_retried_as_absence(self):
        failure = subprocess.CalledProcessError(1, ["gh", "api"])
        with patch.object(record, "read", side_effect=["[[]]", self.commit, failure]), \
                patch.object(record.subprocess, "run", side_effect=self.create):
            with self.assertRaises(subprocess.CalledProcessError) as raised:
                record.ensure_release(self.repo, tag, self.commit)
        self.assertIs(raised.exception, failure)
        self.assertEqual(self.creates, 1)
        self.sleep.assert_not_called()

    def test_rejected_create_requires_published_release(self):
        self.returncode = 1
        self.after_create = []
        with self.assertRaises(subprocess.CalledProcessError):
            self.publish()
        self.assertEqual(self.creates, 1)
        self.assertEqual(self.tag_checks, 7)

    def test_success_without_readback_fails(self):
        self.after_create = []
        with self.assertRaisesRegex(ValueError, "Missing published"):
            self.publish()
        self.assertEqual(self.creates, 1)
        self.assertEqual(self.tag_checks, 7)
        self.assertEqual(self.sleep.call_args_list, [call(1), call(2), call(4), call(8), call(15)])

    def test_unexpected_tag_target(self):
        self.target = "b" * 40
        for self.items in ([], [self.published]):
            with self.assertRaisesRegex(ValueError, "verified commit"):
                self.publish()
        self.assertEqual(self.creates, 0)

    def test_target_changes_during_creation(self):
        with patch.object(record, "read", side_effect=["[[]]", self.commit, json.dumps([[self.published]]),
                                                       "b" * 40]), \
                patch.object(record.subprocess, "run", side_effect=self.create):
            with self.assertRaisesRegex(ValueError, "verified commit"):
                record.ensure_release(self.repo, tag, self.commit)
        self.assertEqual(self.creates, 1)

    def test_bad_listing_cannot_trigger_creation(self):
        for listing in ("[]", "[{}]", "null"):
            with patch.object(record, "read", return_value=listing), \
                    patch.object(record.subprocess, "run", side_effect=self.create):
                with self.assertRaisesRegex(ValueError, "Unexpected release listing"):
                    record.ensure_release(self.repo, tag, self.commit)
        self.assertEqual(self.creates, 0)

    def test_conflicting_releases_remain_untouched(self):
        for self.items in ([dict(self.published, draft=True)], [dict(self.published, prerelease=True)],
                           [dict(self.published, published_at=None)], [self.published, self.published]):
            with self.assertRaisesRegex(ValueError, "Conflicting"):
                self.publish()
        self.assertEqual(self.creates, 0)


if __name__ == "__main__":
    unittest.main()
