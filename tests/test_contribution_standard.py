import importlib.util
from pathlib import Path
import unittest

source = Path(__file__).resolve().parents[1] / "scripts" / "prepare-contribution-standard.py"
spec = importlib.util.spec_from_file_location("standard", source)
standard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(standard)


class Standard(unittest.TestCase):
    def setUp(self):
        self.files = {".github/workflows/ci.yml": "existing CI", ".github/workflows/release.yml": "central handoff"}

    def render(self, audience="public"):
        return standard.additions(set(self.files), self.files.__getitem__, audience, "ci.yml")

    def test_targets_and_second_pass(self):
        expected = {"AGENTS.md", standard.PROCESS, standard.PR}
        expected.update(standard.FORMS + name + ".yml" for name in standard.KINDS)
        changes = self.render()
        self.assertEqual(set(changes), expected)
        self.files.update(changes)
        self.assertEqual({}, self.render())

    def test_preserves_special_cases(self):
        self.files.update({"AGENTS.md": "Keep upstream behavior.\n", standard.PR: "Contributor agreement",
                           standard.FORMS + "setup_help.yml": "support", standard.FORMS + "bug-report.md": "bug"})
        changes = self.render()
        for path in ("AGENTS.md", standard.PR):
            self.assertTrue(changes[path].startswith(self.files[path]))
        self.assertFalse(any("bug_report" in p or "setup_help" in p for p in changes))

    def test_private_tracking_preserves_the_same_release_boundary(self):
        public = self.render()
        private = self.render("private")
        self.assertIn("approved tracker", private[standard.PROCESS])
        self.assertIn("GitHub Issues", public[standard.PROCESS])
        for changes in (public, private):
            self.assertIn("registered central services", changes[standard.PROCESS])
            self.assertIn("read-only", changes[standard.PROCESS])
            self.assertNotIn("{{", changes[standard.PROCESS])
            self.assertFalse(any("/workflows/" in path for path in changes))

    def test_conflicts_require_review(self):
        for path in (standard.PROCESS, ".github/pull_request_template.md", "docs/PULL_REQUEST_TEMPLATE.md",
                     ".github/PULL_REQUEST_TEMPLATE/review.md", "agents.md"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.files[path] = "Custom policy"
                try:
                    self.render()
                finally:
                    del self.files[path]

    def test_workflow_must_exist(self):
        del self.files[".github/workflows/ci.yml"]
        with self.assertRaises(ValueError):
            self.render()

    def test_contributor_guide_link_preserves_existing_rules(self):
        self.files["CONTRIBUTING.md"] = "Read the agreement first.\n"
        self.files.update(self.render())
        guide = self.files["CONTRIBUTING.md"]
        self.assertTrue(guide.startswith("Read the agreement first.\n"))
        self.assertEqual(guide.count(standard.PROCESS), 1)
        self.assertEqual(self.render(), {})


if __name__ == "__main__":
    unittest.main()
