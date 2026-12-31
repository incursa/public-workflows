"""Plan from CI packages and reconcile published NuGet releases without upload credentials."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.error import HTTPError
from urllib.request import urlopen
from xml.etree import ElementTree
from zipfile import ZipFile

FEED = "https://api.nuget.org/v3-flatcontainer"
STABLE = re.compile(r"(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)", re.ASCII)
SHA = re.compile("[0-9a-f]{40}")
SIGNER = "495d14c3c34dca19f4c505eeead21ca4e46e7171182413460c07ee364556e307"
LIMIT = 128 * 1024 * 1024


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def run(*args):
    return subprocess.check_output(args, text=True, timeout=120).strip()


def git(*args):
    return run("git", *args)


def api(path):
    return json.loads(run("gh", "api", f"repos/{os.environ['GITHUB_REPOSITORY']}/{path}"))


def semver(value):
    require(STABLE.fullmatch(value), "Expected stable three-part version")
    return tuple(map(int, value.split(".")))


def next_version(version, bump):
    major, minor, patch = semver(version)
    return [f"{major}.{minor}.{patch+1}", f"{major}.{minor+1}.0", f"{major+1}.0.0"][bump]


def published_version(package):
    try:
        with urlopen(f"{FEED}/{package.lower()}/index.json", timeout=25) as response:
            versions = json.load(response)["versions"]
    except HTTPError as e:
        if e.code == 404:
            return None
        raise
    return max((v for v in versions if STABLE.fullmatch(v)), default=None, key=semver)


def metadata(file):
    with ZipFile(file) as archive:
        spec, = [x for x in archive.infolist() if x.filename.endswith(".nuspec")]
        require(spec.file_size < 1024 * 1024, "Oversized manifest")
        node = ElementTree.fromstring(archive.read(spec)).find("{*}metadata")
        repo = node.find("{*}repository")
        require(repo is not None and repo.get("url", "").removesuffix(".git").rstrip("/") ==
                "https://github.com/" + os.environ["GITHUB_REPOSITORY"], "Wrong package source")
        return node.findtext("{*}id"), node.findtext("{*}version"), repo.get("commit")


def download(folder, package, version):
    key = package.lower()
    file = folder / f"{key}.{version}.nupkg"
    with urlopen(f"{FEED}/{key}/{version}/{file.name}", timeout=60) as response:
        data = response.read(LIMIT + 1)
    require(len(data) <= LIMIT, "Oversized package")
    file.write_bytes(data)
    name, value, sha = metadata(file)
    require((name, value) == (package, version) and SHA.fullmatch(sha), "Unexpected NuGet identity")
    return file, sha


def verify(file):
    subprocess.run(["dotnet", "nuget", "verify", str(file), "--all",
                    "--certificate-fingerprint", SIGNER], check=True, timeout=180, cwd=file.parent)


def compare(current, previous):
    args = ["apicompat", "package", str(current), "--baseline-package", str(previous), "--run-api-compat"]
    for bump, options in [(2, []), (1, ["--enable-strict-mode-for-baseline-validation"])]:
        result = subprocess.run(args + options, cwd=previous.parent, timeout=180, capture_output=True, text=True)
        if result.returncode:
            output = result.stdout + result.stderr
            require(re.search(r"\b(CP|PKV)\d{4}\b", output), "Package API comparison failed")
            return bump
    return 0


def candidates(workflow, sha, event):
    runs = api(f"actions/workflows/{workflow}/runs?branch=main&head_sha={sha}&event={event}&per_page=100")
    require(runs["total_count"] <= 100, "Ambiguous workflow history")
    return [r for r in runs["workflow_runs"] if r["head_sha"] == sha and r["head_branch"] == "main"
            and r["event"] == event and str(r["head_repository"]["id"]) == os.environ["GITHUB_REPOSITORY_ID"]]


def requests(workflow, sha, version):
    return [r for r in candidates(workflow, sha, "workflow_dispatch")
            if r["display_title"] == "Publish " + version and r["run_attempt"] == 1]


def compare_ci(folder, build, previous, head):
    path = folder / "ci"
    run("gh", "run", "download", str(build["id"]), "--repo", os.environ["GITHUB_REPOSITORY"],
        "--pattern", "*packages*", "--dir", str(path))
    found = {}
    for file in path.rglob("*.nupkg"):
        if file.name.endswith(".symbols.nupkg"):
            continue
        name, _, sha = metadata(file)
        require(name in previous and name not in found and sha == head, "Unexpected CI package or source")
        found[name] = file
    require(found.keys() == previous.keys(), "Incomplete CI package set")
    return max(compare(found[name], old) for name, old in previous.items())


def plan(folder):
    env = os.environ
    head = env["GITHUB_SHA"]
    require(env["GITHUB_REF"] == "refs/heads/main" and env["GITHUB_REF_PROTECTED"] == "true"
            and SHA.fullmatch(head) and git("rev-parse", "HEAD") == head, "Expected current protected revision")
    profile = json.loads(Path(".github/signing/producer-profile.json").read_text(encoding="utf-8-sig"))
    require(profile["repository"] == env["GITHUB_REPOSITORY"] and
            str(profile["repository_id"]) == env["GITHUB_REPOSITORY_ID"], "Unexpected repository")
    workflow = profile["workflow"].removeprefix(".github/workflows/")
    require(workflow in ["nuget-release.yml", "publish-nuget-packages.yml"], "Unknown qualifier")
    packages = [i["id"] for i in profile["packages"]] if "packages" in profile else [profile["identity"]]
    require(0 < len(packages) == len(set(packages)) <= 16 and
            all(re.fullmatch("[A-Za-z0-9_.-]+", p) for p in packages), "Invalid identities")
    versions = {published_version(p) for p in packages}
    require(len(versions) == 1, "Wait for complete publication or recover the missing identities")
    latest = versions.pop()
    tags = {s[1:] for s in git("tag", "--list", "v*").splitlines() if STABLE.fullmatch(s[1:])}
    highest = max(tags, key=semver, default=None)
    require(not highest or latest and semver(highest) <= semver(latest), "Git is ahead of NuGet")
    if latest:
        tag = "v" + latest
        if highest == latest:
            base = git("rev-parse", tag + "^{commit}")
            require(base in git("rev-list", "--first-parent", head).splitlines(), "Tag outside main")
            if git("for-each-ref", "--format=%(contents:subject)", "refs/tags/" + tag) == "Verified NuGet release " + tag:
                if not any(r["tag_name"] == tag for r in api("releases?per_page=100")):
                    return "notes", latest, base, workflow
            if not git("diff", "--name-only", base, head, "--", "src", "NuGet", "Directory.*", "global.json", "eng", "packages"):
                return
        downloaded = {p: download(folder, p, latest) for p in packages}
        commits = {s for _, s in downloaded.values()}
        require(len(commits) == 1, "Mismatched package commits")
        commit = commits.pop()
        require(commit in git("rev-list", "--first-parent", head).splitlines(), "Published commit outside main")
        previous = {p: file for p, (file, _) in downloaded.items()}
        historical = env.get("BASELINE", "") == latest + "@" + commit
        if not (historical and env.get("COMPARE_ONLY") == "true"):
            for file in previous.values():
                verify(file)
            if highest != latest:
                require(historical or any(r["conclusion"] == "success" for r in requests(workflow, commit, latest)),
                        "Missing successful promotion request")
                return "tag", latest, commit, workflow
            require(base == commit, "Tag does not match signed release")
        if not git("diff", "--name-only", commit, head, "--", "src", "NuGet", "Directory.*", "global.json", "eng", "packages"):
            return
    if env.get("ENABLE_REQUESTS") != "true":
        print("Publication requests are disabled")
        return
    builds = [r for r in candidates("ci.yml", head, "push") if r["conclusion"] == "success"]
    if not builds:
        print("Waiting for successful main CI")
        return
    if latest:
        version = next_version(latest, compare_ci(folder, builds[0], previous, head))
    else:
        require(not env.get("BASELINE"), "Expected an existing publication")
        version = env["FIRST_VERSION"]
        semver(version)
    if not requests(workflow, head, version):
        return "request", version, head, workflow


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        result = plan(Path(tmp))
    if result:
        action, version, commit, workflow = result
        semver(version)
        require(SHA.fullmatch(commit), "Invalid commit")
        print(action, version, commit)
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf8") as out:
            print(f"action={action}\nversion={version}\ncommit={commit}\nworkflow={workflow}", file=out)
