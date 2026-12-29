import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/validate_roadmap_design.py"
TEMPLATES = ROOT / "templates/roadmap-design"


class RoadmapDesignTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = shutil.copytree(TEMPLATES, Path(temp.name) / "repo")
        self.roadmap = self.root / "ROADMAP.md"
        self.star = self.root / "docs/north-star.md"
        self.design = self.root / "docs/design"
        self.note = self.design / "001-some-direction.md"

    def check(self, *args, expected=0):
        result = subprocess.run(
            [sys.executable, SCRIPT, *args], cwd=self.root, text=True,
            capture_output=True,
        )
        self.assertEqual(result.returncode, expected, result.stderr)
        return result.stderr

    def test_templates(self):
        self.assertEqual(self.check("--strict", TEMPLATES), "")
        shutil.copy(self.design / "_template.md", self.note)
        self.assertEqual(self.check("--strict"), "")

    def test_missing_section(self):
        self.roadmap.write_text("## Now\n## Later\n## Ideas & Explorations\n")
        self.assertIn("ROADMAP.md:2: error", self.check(expected=1))

    def test_wrong_section_order(self):
        self.roadmap.write_text("## Next\n## Now\n## Later\n## Ideas & Explorations\n")
        self.assertIn("ROADMAP.md:1: error", self.check(expected=1))

    def test_missing_files(self):
        for path in (self.roadmap, self.star, self.design / "README.md",
                     self.design / "_template.md"):
            with self.subTest(path=path.name):
                path.unlink()
                message = f"{path.relative_to(self.root)}:1: error: missing required file"
                self.assertIn(message, self.check(expected=1))
                shutil.copy(TEMPLATES / path.relative_to(self.root), path)

    def test_north_star_line_budget(self):
        self.star.write_text("Line\n" * 120)
        self.assertEqual(self.check("--strict"), "")
        self.star.write_text("Line\n" * 121)
        self.assertIn("docs/north-star.md:121: warning", self.check())
        self.assertIn("docs/north-star.md:121: error", self.check("--strict", expected=1))

    def test_status_formats(self):
        for index, status in enumerate(("Idea", "Exploring", "Ready to Spec", "Adopted", "Parked")):
            (self.design / f"{index:03}-inline.md").write_text(f"Status: {status}\n")
            (self.design / f"{index:03}-heading.md").write_text(f"## Status\n\n{status}\n")
        self.assertEqual(self.check("--strict"), "")

    def test_invalid_status(self):
        self.note.write_text("## Status\n\nIn Progress\n")
        self.assertIn(f"{self.note.name}:3: error: invalid Status", self.check(expected=1))

    def test_missing_status(self):
        self.note.write_text("# Direction\n\n```\nStatus: Idea\n```\n")
        self.assertIn(f"{self.note.name}:1: error: missing Status", self.check(expected=1))

    def test_malformed_note_names(self):
        for name in ("1-short.md", "002-Bad_Name.md", "003-two--words.md"):
            (self.design / name).write_text("Status: Idea\n")
        warnings = self.check()
        self.assertEqual(warnings.count(": warning:"), 3)
        self.assertIn("1-short.md:1: error", self.check("--strict", expected=1))

    def test_broken_links(self):
        self.star.write_text("[Missing](missing.md)\n")
        self.note.write_text("Status: Idea\n\n[Code](../../missing.py)\n")
        with self.roadmap.open("a") as roadmap:
            roadmap.write("\n[Missing]: docs/missing.md\n")
        errors = self.check(expected=1)
        self.assertIn("docs/north-star.md:1: error: broken relative link", errors)
        self.assertIn(f"{self.note.name}:3: error: broken relative link", errors)
        self.assertIn("broken relative link: docs/missing.md", errors)

    def test_heading_anchors(self):
        self.star.write_text("# Area map\n[Here](#area-map) [Next](../ROADMAP.md#next)\n")
        self.assertEqual(self.check("--strict"), "")
        self.star.write_text("[Here](#missing) [There](../ROADMAP.md#missing)\n")
        self.assertEqual(self.check(expected=1).count("missing heading anchor"), 2)

    def test_fenced_examples_and_external_links(self):
        self.star.write_text(
            "````markdown\n[Missing](bad.md)\n```\n[Still fenced](bad.md)\n````\n"
            "~~~text\n[Missing](bad.md)\n~~~\n"
            "[Site](https://example.org) [Email](mailto:test@example.org)\n"
        )
        self.assertEqual(self.check("--strict"), "")
        with self.star.open("a") as star:
            star.write("[Outside](missing.md)\n")
        self.assertIn("docs/north-star.md:10: error", self.check(expected=1))
