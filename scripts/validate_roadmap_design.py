"""Check a repository's roadmap, north star, and design notes."""

import argparse
import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

SECTIONS = ("Now", "Next", "Later", "Ideas & Explorations")
STATUSES = ("Idea", "Exploring", "Ready to Spec", "Adopted", "Parked")
NORTH_STAR_LINES = 120
ROADMAP = Path("ROADMAP.md")
NORTH_STAR = Path("docs/north-star.md")
DESIGN = Path("docs/design")
REQUIRED = (ROADMAP, NORTH_STAR, DESIGN / "README.md", DESIGN / "_template.md")
NOTE_NAME = re.compile(r"[0-9]{3}-[a-z0-9]+(?:-[a-z0-9]+)*\.md")
HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+?)\s*$")
# Inline destinations and reference definitions, including <paths with spaces>.
LINK = re.compile(
    r"(?:\]\(\s*|^ {0,3}\[[^]]+\]:\s*)"
    r"(?:<([^>]+)>|((?:[^\s()]|\([^()]*\))+))"
)


def prose(lines):
    """Yield original line numbers and text outside Markdown fences."""
    fence = None
    for number, line in enumerate(lines, 1):
        if fence:
            marker = line.strip()
            if marker.startswith(fence) and not marker.strip(fence[0]):
                fence = None
        else:
            opening = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
            if opening:
                fence = opening[1]
            else:
                yield number, line


def headings(lines):
    for number, line in lines:
        match = HEADING.match(line)
        if match:
            yield number, len(match[1]), re.sub(r"\s+#+$", "", match[2])


def check_roadmap(lines, end, report):
    expected = iter(SECTIONS)
    for number, level, title in headings(lines):
        if level != 2:
            continue
        section = next(expected, None)
        if section is None:
            report(ROADMAP, number, f"unexpected section '## {title}'")
            return
        if title != section:
            report(ROADMAP, number, f"expected '## {section}', found '## {title}'")
            return
    missing = next(expected, None)
    if missing:
        report(ROADMAP, end, f"missing section '## {missing}'")


def anchors(path):
    lines = path.read_text(encoding="utf-8").splitlines()
    names = set()
    for _, _, title in headings(prose(lines)):
        slug = re.sub(r"[^\w -]", "", title.lower()).replace(" ", "-")
        name = slug
        suffix = 1
        while name in names:
            name = f"{slug}-{suffix}"
            suffix += 1
        names.add(name)
    return names


def link_error(source, destination):
    url = urlsplit(destination)
    if url.scheme or url.netloc or url.path.startswith("/"):
        return
    target = source.parent / unquote(url.path) if url.path else source
    if not (target.is_file() or target.is_dir()):
        return f"broken relative link: {destination}"
    if url.fragment and target.is_file() and target.suffix.lower() == ".md":
        if unquote(url.fragment) not in anchors(target):
            return f"missing heading anchor: {destination}"


def note_status(lines):
    content = ((number, line.strip()) for number, line in lines if line.strip())
    for number, line in content:
        if re.fullmatch(r"##\s+Status", line):
            return next(content, (number, ""))
        match = re.fullmatch(r"(?:[-*] )?Status:\s*(.*)", line.replace("**", ""))
        if match:
            return number, match[1]
    return 1, ""


def validate(root, strict=False):
    failed = False

    def report(path, number, message, warning=False):
        nonlocal failed
        level = "warning" if warning and not strict else "error"
        print(f"{path}:{number}: {level}: {message}", file=sys.stderr)
        if level == "error":
            failed = True

    notes = {DESIGN / p.name for p in (root / DESIGN).glob("*.md")}
    for path in sorted(notes.union(REQUIRED)):
        source = root / path
        if not source.is_file():
            report(path, 1, "missing required file")
            continue
        try:
            raw = source.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeError) as error:
            report(path, 1, str(error))
            continue

        lines = list(prose(raw))
        if path == ROADMAP:
            check_roadmap(lines, len(raw) + 1, report)
        elif path == NORTH_STAR and len(raw) > NORTH_STAR_LINES:
            report(path, NORTH_STAR_LINES + 1,
                   f"north star exceeds {NORTH_STAR_LINES} lines ({len(raw)})", warning=True)
        elif path not in REQUIRED:
            if not NOTE_NAME.fullmatch(path.name):
                report(path, 1, "expected note name NNN-short-title.md", warning=True)
            if re.match(r"[0-9]{3}-", path.name):
                number, status = note_status(lines)
                if not status:
                    report(path, number, "missing Status")
                elif status not in STATUSES:
                    allowed = ", ".join(STATUSES)
                    report(path, number, f"invalid Status '{status}', expected {allowed}")

        for number, line in lines:
            for match in LINK.finditer(line):
                destination = match[1] or match[2]
                try:
                    error = link_error(source, destination)
                except (OSError, ValueError) as exc:
                    error = f"cannot check {destination}: {exc}"
                if error:
                    report(path, number, error)
    return not failed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, nargs="?", default=Path.cwd(),
                        help="repository root (default: current directory)")
    parser.add_argument("--strict", action="store_true", help="treat warnings as errors")
    args = parser.parse_args()
    return 0 if validate(args.root, args.strict) else 1


if __name__ == "__main__":
    sys.exit(main())
