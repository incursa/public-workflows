import importlib.util
import os
from pathlib import Path
from subprocess import CompletedProcess
import unittest
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("release", root / "scripts/release.py")
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)
head = "a" * 40
old = "b" * 40


class ReleaseTests(unittest.TestCase):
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
            self.assertIsNone(release.plan(root))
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
            requests.return_value = [{"conclusion": "success"}]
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
