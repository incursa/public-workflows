"""Print an additive patch for a committed tree. No network or checkout changes."""
import argparse
import difflib
from pathlib import Path
import re
import subprocess
import sys

TEMPLATES = Path(__file__).resolve().parents[1] / "templates" / "contributions"
PROCESS = ".github/CONTRIBUTION_WORKFLOW.md"
PR = ".github/PULL_REQUEST_TEMPLATE.md"
FORMS = ".github/ISSUE_TEMPLATE/"
KINDS = {"bug_report": ("bug", "bug_report"), "feature_request": ("feature", "feature_request"),
         "documentation": ("docs", "documentation"), "maintenance": ("maintenance", "task")}
PROFILES = {
    "public": (
        "Use GitHub Issues for public engineering work. Keep sensitive reports in the project's private reporting channel.",
        "Use synthetic examples and sanitized logs. Omit private project names, internal links, customer information and credentials.",
    ),
    "private": (
        "Use the existing approved tracker. Link the requirement, design and verification evidence where required. "
        "Reuse an existing reference instead of duplicating the same work in two trackers.",
        "Keep issues, branches, artifacts and project views inside the approved access boundary. "
        "Do not copy restricted material to public issues, forks or boards. Keep credentials and personal data out of reports.",
    ),
}


def template(name):
    return (TEMPLATES / name).read_text(encoding="utf-8").rstrip() + "\n"


def additions(paths, read, audience, checks):
    if not re.fullmatch(r"[a-zA-Z0-9_-]+\.ya?ml", checks) or ".github/workflows/" + checks not in paths:
        raise ValueError("Choose the existing CI workflow filename")
    names = {path.casefold() for path in paths}
    if len(names) != len(paths):
        raise ValueError("Review case collisions before adoption")
    result = {}
    tracking, privacy = PROFILES[audience]
    process = template("workflow.md").replace("{{tracking}}", tracking).replace("{{privacy}}", privacy)
    process = process.replace("{{checks}}", "workflows/" + checks)
    if PROCESS in paths and read(PROCESS) != process:
        raise ValueError("Existing workflow guidance differs. Reconcile it manually.")
    if PROCESS not in paths:
        result[PROCESS] = process

    def append(path, heading, snippet, marker):
        old = read(path) if path in paths else ""
        if marker in old:
            return
        if snippet.splitlines()[0] in old:
            raise ValueError("Review the existing section in " + path)
        start = old if old else heading + "\n"
        result[path] = start + ("\n" if start.endswith("\n") else "\n\n") + snippet

    guidance = template("guidance.md")
    append("AGENTS.md", "# Repository guidance", guidance, guidance.strip())
    if "CONTRIBUTING.md" in paths:
        note = ("## Issue and review workflow\n\n"
                "See the [contribution workflow](.github/CONTRIBUTION_WORKFLOW.md) "
                "for issue scope, branch ownership, verification and review.\n")
        append("CONTRIBUTING.md", "# Contributing", note, ".github/CONTRIBUTION_WORKFLOW.md")
    alternatives = ("pull_request_template.md", "docs/pull_request_template.md")
    if any(p in names for p in alternatives) or any(
            re.match(r"^(?:\.github/|docs/)?pull_request_template/", p) for p in names):
        raise ValueError("Review custom pull request templates before adoption")
    review = template("review.md")
    append(PR, "## Summary\n\nDescribe the change and who it affects.", review, review.strip())
    forms = {Path(p).stem.casefold().replace("-", "_") for p in paths if p.startswith(FORMS)}
    for stem, equivalents in KINDS.items():
        if not forms.intersection(equivalents):
            result[FORMS + stem + ".yml"] = template(stem + ".yml")
    for path in result:
        if path.casefold() in names and path not in paths:
            raise ValueError("Review existing filename casing for " + path)
    return result


def diff(path, before, after):
    old = "/dev/null" if before is None else "a/" + path
    new = "b/" + path
    lines = [f"diff --git a/{path} {new}\n"]
    if before is None:
        lines.append("new file mode 100644\n")
    for line in difflib.unified_diff((before or "").splitlines(True), after.splitlines(True), old, new):
        lines.append(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n")
    return "".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository", type=Path)
    parser.add_argument("--revision", default="HEAD")
    parser.add_argument("--audience", required=True, choices=PROFILES)
    parser.add_argument("--checks", required=True, help="Filename under .github/workflows")
    parser.add_argument("--check", action="store_true", help="List outstanding paths and exit 1 for drift")
    args = parser.parse_args()

    def git(*argv):
        return subprocess.check_output(["git", "--no-optional-locks", "--no-lazy-fetch", "-C",
                                        str(args.repository), *argv]).decode("utf-8")

    commit = git("rev-parse", "--verify", "--end-of-options", args.revision + "^{commit}").strip()
    records = git("ls-tree", "-rz", commit).split("\0")
    modes = {r.split("\t", 1)[1]: r.split(" ", 1)[0] for r in records if r}

    def read(path):
        if modes[path] not in ("100644", "100755"):
            raise ValueError("Expected a regular file at " + path)
        return git("show", commit + ":" + path)

    changes = additions(set(modes), read, args.audience, args.checks)
    if args.check:
        for name in sorted(changes):
            print(name)
        return int(bool(changes))
    patch = "".join(diff(name, read(name) if name in modes else None, changes[name]) for name in sorted(changes))
    sys.stdout.buffer.write(patch.encode("utf-8"))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
