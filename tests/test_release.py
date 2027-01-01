import importlib.util
import os
from pathlib import Path
from subprocess import CompletedProcess
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

root = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("release", root / "scripts/release.py")
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)
head = "a" * 40
old = "b" * 40


class ReleaseTests(unittest.TestCase):
    @patch.dict(os.environ, GITHUB_REPOSITORY="test/lib", GITHUB_REPOSITORY_ID="7")
    def test_pending_previous_commit_and_failed_attempts(self):
        def run(sha, conclusion, title="Publish 1.2.0", attempt=1):
            return dict(id=987, head_sha=sha, head_branch="main", head_repository={"id": 7},
                        event="workflow_dispatch", display_title=title, run_attempt=attempt, conclusion=conclusion)

        with patch.object(release, "api") as api, patch("builtins.print") as log:
            for status in ("failure", "cancelled", "success", None):
                api.return_value = {"total_count": 1, "workflow_runs": [run(head, status)]}
                self.assertFalse(release.can_request("ci.yml", head, "1.2.0"))
                if status in ("failure", "cancelled"):
                    self.assertIn("::warning::", log.call_args.args[0])
            api.return_value = {"total_count": 1, "workflow_runs": [run(head, "failure", attempt=2)]}
            self.assertFalse(release.can_request("ci.yml", head, "1.2.0"))
            for status in ("success", None):
                api.return_value = {"total_count": 1, "workflow_runs": [run(old, status)]}
                self.assertFalse(release.can_request("ci.yml", head, "1.2.0"))
                self.assertIn("created=", api.call_args.args[0])
                self.assertIn("987", log.call_args.args[0])
            api.return_value = {"total_count": 2, "workflow_runs": [
                run(old, "failure"), run(old, "success", "Publish 1.1.0")]}
            self.assertTrue(release.can_request("ci.yml", head, "1.2.0"))
            api.return_value = {"total_count": 101, "workflow_runs": []}
            with self.assertRaisesRegex(ValueError, "Ambiguous"):
                release.can_request("ci.yml", head, "1.2.0")

    @patch.dict(os.environ, GITHUB_REPOSITORY="test/lib")
    def test_check_comparison_inputs_before_api_diff(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(release, "run"), \
                patch.object(release, "compare", return_value=1) as compare:
            folder = Path(tmp)
            (folder / "ci").mkdir()

            def pack(name, version, sha=head):
                with ZipFile(folder / "ci" / (name + ".nupkg"), "w") as archive:
                    archive.writestr(name + ".nuspec", f'<package><metadata><id>{name}</id><version>{version}</version>'
                                     f'<repository url="https://github.com/test/lib" commit="{sha}"/></metadata></package>')

            def check():
                return release.compare_ci(folder, {"id": 8}, {"A": "a", "B": "b"}, head, "2.3.2")

            pack("A", "2.3.0")
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                check()
            pack("B", "2.3.0")
            with self.assertRaises(release.StaleComparison):
                check()
            pack("B", "2.4.0")
            with self.assertRaisesRegex(ValueError, "Inconsistent"):
                check()
            pack("A", "2.4.0")
            with self.assertRaisesRegex(ValueError, "published baseline"):
                check()
            pack("A", "2.3.2", old)
            pack("B", "2.3.2")
            with self.assertRaisesRegex(ValueError, "source"):
                check()
            compare.assert_not_called()
            pack("A", "2.3.2")
            self.assertEqual(check(), 1)
            self.assertEqual(compare.call_count, 2)

    @patch.dict(os.environ, GITHUB_SHA=head, GITHUB_REF="refs/heads/main", GITHUB_REF_PROTECTED="true",
                GITHUB_REPOSITORY="test/lib", GITHUB_REPOSITORY_ID="7", ENABLE_REQUESTS="true",
                BASELINE="", COMPARE_ONLY="false")
    def test_reconciliation_after_tag(self):
        profile = '{"repository":"test/lib","repository_id":7,"workflow":".github/workflows/nuget-release.yml",' \
                  '"packages":[{"id":"One"}]}'

        def git(*args):
            if args[0] == "rev-parse":
                return head if args[1] == "HEAD" else old
            return {"tag": "v1.0.0", "rev-list": head+"\n"+old, "diff": "src/file",
                    "for-each-ref": "Verified NuGet release v1.0.0"}[args[0]]

        build = dict(id=321, conclusion="success", run_attempt=1)
        notes = dict(tag_name="v1.0.0", draft=False, prerelease=False)
        with patch.object(release, "git", side_effect=git), patch.object(Path, "read_text", return_value=profile), \
                patch.object(release, "published_version", return_value="1.0.0"), \
                patch.object(release, "api", return_value=[]) as api, \
                patch.object(release, "candidates", return_value=[build]), \
                patch.object(release, "compare_ci", side_effect=release.StaleComparison()) as compare, \
                patch.object(release, "verify") as verify, \
                patch.object(release, "download", return_value=(Path("file"), old)) as download:
            self.assertEqual(release.plan(root)[:3], ("notes", "1.0.0", old))
            verify.assert_called_once()
            download.return_value = (Path("file"), head)
            with self.assertRaisesRegex(ValueError, "Tag does not match"):
                release.plan(root)
            download.return_value = (Path("file"), old)
            verify.side_effect = ValueError("Invalid signature")
            with self.assertRaisesRegex(ValueError, "Invalid signature"):
                release.plan(root)
            verify.side_effect = None
            for conflict in ([dict(notes, draft=True)], [dict(notes, prerelease=True)], [notes, notes]):
                api.return_value = conflict
                with self.assertRaisesRegex(ValueError, "Unexpected draft"):
                    release.plan(root)
            compare.assert_not_called()
            api.return_value = [notes]
            self.assertEqual(release.plan(root), ("refresh-ci", "1.0.0", head, "ci.yml", 321))
            build["run_attempt"] = 2
            with self.assertRaises(release.StaleComparison):
                release.plan(root)
            build["conclusion"] = None
            self.assertIsNone(release.plan(root))

    def test_version(self):
        self.assertEqual([release.next_version("2.7.1", i) for i in range(3)], ["2.7.2", "2.8.0", "3.0.0"])
        for version in ("2.0", "01.2.3", "2.0.0-dev", "1.0.0\nfoo"):
            with self.assertRaises(ValueError):
                release.semver(version)

    def test_api_comparison(self):
        ok = CompletedProcess([], 0)
        difference = CompletedProcess([], 1, "error CP0001", "")
        error = CompletedProcess([], 1, "tool failed", "")
        with patch.object(release.subprocess, "run", side_effect=[ok, ok, ok, difference, difference, error]):
            for bump in range(3):
                self.assertEqual(release.compare(Path("current"), Path("old")), bump)
            with self.assertRaises(ValueError):
                release.compare(Path("current"), Path("old"))

    @patch.dict(os.environ, GITHUB_SHA=head, GITHUB_REF="refs/heads/main", GITHUB_REF_PROTECTED="true",
                GITHUB_REPOSITORY="test/lib", GITHUB_REPOSITORY_ID="7", ENABLE_REQUESTS="true",
                FIRST_VERSION="1.0.0", BASELINE="", COMPARE_ONLY="false")
    def test_plan(self):
        profile = '{"repository":"test/lib","repository_id":7,"workflow":".github/workflows/nuget-release.yml",' \
                  '"packages":[{"id":"One"},{"id":"Two"}]}'
        def git(*args):
            return {"rev-parse": head, "tag": "", "rev-list": head+"\n"+old, "diff": "src/file"}[args[0]]
        with patch.object(release, "git", side_effect=git), patch.object(Path, "read_text", return_value=profile), \
                patch.object(release, "published_version", return_value=None) as published, \
                patch.object(release, "requests", return_value=[]) as requests, \
                patch.object(release, "candidates", return_value=[]) as ci, \
                patch.object(release, "verify") as verify, \
                patch.object(release, "download", return_value=(Path("file"), old)) as download:
            self.assertIsNone(release.plan(root))
            ci.return_value = [{"conclusion": "success"}]
            self.assertEqual(release.plan(root)[:3], ("request", "1.0.0", head))
            requests.return_value = [{"conclusion": "failure"}]
            # Assert the simulated failure without emitting an Actions annotation.
            with patch("builtins.print") as log:
                self.assertIsNone(release.plan(root))
                self.assertTrue(any(call.args[0].startswith("::warning::Qualification for 1.0.0 did not succeed.")
                                    for call in log.call_args_list))
            published.side_effect = [None, "1.0.0"]
            with self.assertRaisesRegex(ValueError, "complete publication"):
                release.plan(root)
            published.side_effect = None
            published.return_value = "1.0.0"
            download.side_effect = [(Path("file"), old), (Path("file"), head)]
            with self.assertRaisesRegex(ValueError, "Mismatched"):
                release.plan(root)
            download.side_effect = None
            with self.assertRaisesRegex(ValueError, "successful promotion"):
                release.plan(root)
            requests.return_value = [{"conclusion": "success", "run_attempt": 2}]
            with self.assertRaisesRegex(ValueError, "successful promotion"):
                release.plan(root)
            requests.return_value = [{"conclusion": "success", "run_attempt": 1}]
            verify.reset_mock()
            self.assertEqual(release.plan(root)[:3], ("tag", "1.0.0", old))
            self.assertEqual(verify.call_count, 2)
            verify.side_effect = ValueError("Invalid signature")
            with self.assertRaisesRegex(ValueError, "Invalid signature"):
                release.plan(root)
            with patch.dict(os.environ, BASELINE="1.0.0@"+old, COMPARE_ONLY="true"), \
                    patch.object(release, "compare_ci", return_value=1):
                requests.return_value = []
                self.assertEqual(release.plan(root)[:3], ("request", "1.1.0", head))


if __name__ == "__main__":
    unittest.main()
