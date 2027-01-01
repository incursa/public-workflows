"""Reconcile an immutable release tag and published notes for a verified commit."""
import json
import os
import re
import subprocess
import sys
import time


def read(*args):
    return subprocess.check_output(args, text=True, timeout=120).strip()


def tag_exists(remote, ref, commit):
    # Annotated tags advertise both the tag object and the peeled commit.
    peeled = ref + "^{}"
    remote_refs = read("git", "ls-remote", "--tags", remote, ref, peeled)
    if not remote_refs:
        return False
    refs = {name: sha for sha, name in (line.split("\t") for line in remote_refs.splitlines())}
    if ref not in refs or refs.get(peeled, refs[ref]) != commit:
        raise ValueError(f"{ref} does not point to the verified commit")
    return True


def ensure_tag(remote, owner, tag, commit):
    if read("git", "rev-parse", "HEAD") != commit:
        raise ValueError("Expected checkout of the verified commit")
    ref = f"refs/tags/{tag}"
    if tag_exists(remote, ref, commit):
        print(f"{tag} already points to {commit}")
        return
    subprocess.run(["git", "-c", f"user.name={owner}", "-c", f"user.email={owner}@users.noreply.github.com",
                    "tag", "-a", tag, commit, "-m", f"Verified NuGet release {tag}"], check=True, timeout=30)
    # Another run may win after the read. Never overwrite a remote tag.
    push = subprocess.run(["git", "push", remote, f"{ref}:{ref}"], timeout=120)
    if not tag_exists(remote, ref, commit):
        push.check_returncode()
        raise ValueError(f"Missing remote {ref} after push")
    print(f"Confirmed {tag} at {commit}")


def release_exists(repo, tag, commit):
    # Listing also exposes drafts to the contents-write job. Never edit or publish one.
    pages = json.loads(read("gh", "api", "--paginate", "--slurp", f"repos/{repo}/releases?per_page=100"))
    if not isinstance(pages, list) or not pages or not all(isinstance(page, list) for page in pages):
        raise ValueError("Unexpected release listing")
    matches = [item for page in pages for item in page if item["tag_name"] == tag]
    if matches and (len(matches) != 1 or matches[0]["draft"] is not False
                    or matches[0]["prerelease"] is not False or not matches[0]["published_at"]):
        raise ValueError(f"Conflicting release for {tag}")
    # A short name can also resolve to a branch. Check the full tag ref on every attempt.
    target = read("gh", "api", f"repos/{repo}/commits/refs/tags/{tag}", "--jq", ".sha")
    if target != commit:
        raise ValueError(f"{tag} does not point to the verified commit")
    return bool(matches)


def ensure_release(repo, tag, commit):
    if release_exists(repo, tag, commit):
        print(f"Release {tag} already published at {commit}")
        return
    create = subprocess.run(["gh", "release", "create", tag, "--repo", repo, "--verify-tag",
                             "--target", commit, "--generate-notes", "--title", tag], timeout=120)
    # A successful create or a concurrent publisher can precede visibility in the
    # release listing. Retry only an absent release, checking the tag each time.
    for delay in (0, 1, 2, 4, 8, 15):
        if delay:
            print(f"Waiting {delay}s for {tag} to appear in the release listing")
            time.sleep(delay)
        if release_exists(repo, tag, commit):
            print(f"Confirmed published release {tag} at {commit}")
            return
    create.check_returncode()
    raise ValueError(f"Missing published release for {tag} after creation")


if __name__ == "__main__":
    repo = os.environ["GITHUB_REPOSITORY"]
    commit = os.environ["COMMIT"]
    version = os.environ["VERSION"]
    if not re.fullmatch("[a-f0-9]{40}", commit) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("Expected a commit SHA and stable version")
    if sys.argv[1:] == ["tag"]:
        ensure_tag(f"git@github.com:{repo}.git", os.environ["GITHUB_REPOSITORY_OWNER"], "v" + version, commit)
    elif sys.argv[1:] == ["notes"]:
        ensure_release(repo, "v" + version, commit)
    else:
        raise ValueError("Expected tag or notes")
