# Incursa public workflows

Reusable, auditable release automation for Incursa public repositories.

## Dual NuGet publication

The [`publish-nuget-dual`](.github/actions/publish-nuget-dual/action.yml)
composite action promotes the exact package files produced by a caller to the
Incursa public feed and then to NuGet.org. The caller retains authority for its
protected GitHub environment, reviewers, package allowlist, and credentials.

The action:

- refuses to run for a non-public source repository;
- requires an exact allowlist of package IDs;
- records package IDs, versions, SHA-256 hashes, repository, and commit in a
  publication manifest;
- publishes to the Incursa public feed first and verifies an anonymous
  byte-for-byte read-back;
- submits all missing local files to NuGet.org before waiting for indexing, then
  verifies every package entry except NuGet.org's repository signature; and
- safely resumes a partial release only when the already-published content
  matches.

Callers should pin this action to a full commit SHA.

```yaml
- uses: incursa/public-workflows/.github/actions/publish-nuget-dual@FULL_COMMIT_SHA
  with:
    packages-directory: out
    expected-package-ids: |
      Incursa.Example
      Incursa.Example.AspNetCore
    github-token: ${{ github.token }}
    incursa-api-key: ${{ secrets.NUGET_INCURSA_PUBLIC_PUBLISH_TOKEN }}
    nuget-api-key: ${{ secrets.NUGET_API_KEY }}
```

## NuGet.org trusted publication

The [`publish-nuget-trusted`](.github/actions/publish-nuget-trusted/action.yml)
composite action is the preferred path for public repositories that publish
only to NuGet.org. It requests a one-hour credential from NuGet.org by using
the calling job's GitHub OIDC identity, applies the same public-repository and
package-allowlist checks, publishes, and verifies NuGet.org read-back. No
long-lived NuGet.org API key is stored in GitHub.

This is a composite action rather than a reusable workflow so the OIDC token
continues to identify the caller's repository and workflow file. Configure a
NuGet.org trusted-publishing policy for that caller and protect its publication
job with a GitHub environment whose required reviewers hold release authority.

The calling job must grant `id-token: write` and should pin the action to a full
commit SHA:

```yaml
permissions:
  actions: read
  contents: read
  id-token: write

steps:
  - uses: incursa/public-workflows/.github/actions/publish-nuget-trusted@FULL_COMMIT_SHA
    with:
      packages-directory: out
      expected-package-ids: |
        Incursa.Example
        Incursa.Example.AspNetCore
      github-token: ${{ github.token }}
      nuget-user: McAravey
```

## Roadmap and design

Use the [roadmap and design standard](docs/roadmap-and-design-standard.md)
to set up a roadmap, north star, and design notes. Copy the
[starter files](templates/roadmap-design/) and run the
[PowerShell 7 validator](scripts/validate-roadmap-design.ps1) locally or in CI.

## Signed public package releases

Call [release-nuget.yml](.github/workflows/release-nuget.yml) at a reviewed full commit SHA after successful main CI and on a reconciliation schedule. Grant the planning workflow actions write and contents read. For a tag or notes result, pass its action, version and commit outputs to the tag-release action at the same revision in a separate job with contents write. Do not inherit secrets. The release-tags environment in the caller supplies its repository-specific tag key only to the tag job.

The planner reads the public package IDs from the caller's producer profile and compares main CI package artifacts with the latest complete NuGet.org batch. Breaking changes select a major bump, additions select a minor bump and implementation changes select a patch. Configure first_version for new packages. Each qualification workflow checks the expected commit before it constructs the batch. Enable AUTOMATIC_NUGET_RELEASE only after enrollment.

For migration, baseline accepts an exact version@commit pair. A signed baseline can restore a missing tag after verification. Set compare_only for a historical version that must never be tagged by this workflow. No signing or feed publishing credentials are accepted. After publication, the workflow verifies the signed package set and source commit before tagging and generating release notes.

### Comparison builds and recovery

On a main push, check out the full tag history. Build and pack all comparison
packages at the latest stable release version reachable from main. Use the
same version throughout the build. Upload the complete package set as a CI
artifact with `packages` in its name. The producer builds the final candidate
at the version selected by the planner.

When a new release lands during CI, the planner can rerun the successful push
build once at the same main commit. A second mismatch, mixed versions or a
regressed assembly version stops planning. Check the tag, package version and
build properties before retrying.

The planner does not retry failed or cancelled qualifications. It also checks
the previous 14 days of main dispatches for an outstanding request for the
same version on another commit. If it warns about an earlier request, check
the signing queue and feed before requesting a replacement. Resolve any
partially published batch first. A replacement must be a fresh qualification
of the intended main revision and still needs the central review.

Reconciliation verifies the published packages before recovering missing
notes. The tag job accepts an existing tag only at the verified commit and
accepts existing release notes only for a published stable release. A conflicting
tag, draft or prerelease needs maintainer review. The job never moves a tag.

## Contribution workflow

See the [contribution standard](docs/contribution-standard.md) for issue intake, parallel work, review and the public and private adoption process.
