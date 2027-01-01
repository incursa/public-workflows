"""Exercise the release planner with real net10.0 packages and the workflow's ApiCompat tool."""
import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest

root = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("release", root / "scripts/release.py")
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


def pack(folder, body, version="2.3.2"):
    folder.mkdir()
    (folder / "Fixture.csproj").write_text("""<Project Sdk="Microsoft.NET.Sdk">
    <PropertyGroup>
      <TargetFramework>net10.0</TargetFramework>
      <IsPackable>true</IsPackable>
    </PropertyGroup>
</Project>""", encoding="utf-8")
    (folder / "Library.cs").write_text("public class Library {" + body + "}", encoding="utf-8")
    subprocess.run(["dotnet", "pack", "-c", "Release", "--nologo", "--verbosity", "quiet",
                    "-p:Version=" + version, "--output", "packages"], cwd=folder, check=True, timeout=120)
    package, = (folder / "packages").glob("*.nupkg")
    return package


class PackageTests(unittest.TestCase):
    def test_api_and_version_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            (work / "NuGet.Config").write_text(
                "<configuration><packageSources><clear/></packageSources></configuration>", encoding="utf-8")
            existing = "public int Read() => 1;"
            previous = pack(work / "published", existing)
            with self.assertRaisesRegex(ValueError, "Assembly version regressed"):
                release.compare(pack(work / "stale", existing, "2.3.0"), previous)
            for change, body, expected in [
                ("internal", "public int Read() => 2;", "2.3.3"),
                ("addition", existing + "public void Write() {}", "2.4.0"),
                ("removal", "", "3.0.0"),
            ]:
                with self.subTest(change=change):
                    bump = release.compare(pack(work / change, body), previous)
                    self.assertEqual(release.next_version("2.3.2", bump), expected)


if __name__ == "__main__":
    unittest.main()
