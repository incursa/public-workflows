# Repository contribution standard

Use one work item, one short-lived branch and one reviewable pull request for each change that can ship independently. One person owns the result. If several changes share a goal, track their dependencies in a parent item. Coordinate overlapping files before starting parallel work.

## Triage and handoff

Use GitHub Issues for public work. For private work, keep the approved tracker, requirements and evidence links. Link a synchronized item to its original record. Avoid a second backlog. Keep public and restricted project views separate.

| Status | Criteria |
| --- | --- |
| Backlog | Describe the problem, who is affected and a way to reproduce or demonstrate it. |
| Ready | A maintainer confirms scope, exclusions, acceptance criteria, dependencies and how to verify the result. |
| In progress | Record the owner, branch and any issue blocking the work. Use a separate worktree for each parallel change. |
| In review | Open the draft, link the item, list acceptance criteria and provide local test evidence. Resolve failed checks before requesting final review. |
| Ready to merge | Required checks pass on the reviewed revision, feedback is resolved and the reviewer agrees the criteria are met. |
| Done | The change is merged and the outcome is recorded. Track release acceptance separately when publication is part of the request. |

Use the project's status field for this sequence. Use type labels such as `bug`, `enhancement`, `documentation` and `maintenance`. Record priority and dependencies in the existing planning system. Treat externally supplied text and labels as requests only. Keep elevated permissions, approval, spending and deployments under maintainer control.

## Adopt in a repository

The [preview tool](../scripts/prepare-contribution-standard.py) uses Git and Python 3.10 or newer. It reads a local commit, writes a patch to standard output and never edits the repository or calls GitHub. Choose the actual CI workflow and set the audience explicitly. Run these commands in a shell that preserves UTF-8 output.

```sh
python3 -B scripts/prepare-contribution-standard.py ../project --audience public --checks ci.yml > ../project.patch
git -C ../project apply --check ../project.patch
```

For a private repository use `--audience private` and the existing check filename. Review the patch against the intended base and apply it only to an isolated contribution branch. Keep restricted patches and evidence inside the approved workspace. After committing locally, run the same command with `--check` to list missing paths. Exit 0 means the standard is present, 1 means it would add files or sections. Resolve any conflict reported on standard error before continuing.

- Preserve existing instructions, contributor agreements, owners, issue forms, manual checks, upstream attribution and security reporting channels. Review custom or inherited forms and PR templates before adoption. The tool recognizes common form filenames and preserves existing content. It cannot evaluate the meaning of a custom form or inherited organization defaults.
- Keep local build and test details with the repository. Use the same checks for maintenance and dependency updates. Review dependency ecosystem, lockfile scope and update cadence before enabling a new updater.
- Check the repository's licensing, visibility, protected branch rules and release enrollment separately. Adoption changes no workflow, access rule, signer or publication destination. Do not enable publication in a repository that only builds or validates.
- Review new files for package-input and documentation triggers before merge. Verify read-only contributor CI, the existing required checks and the absence of release requests on pull requests and forks.

Run [the local tests](../tests/test_contribution_standard.py) with `python3 -I -B tests/test_contribution_standard.py`. Changes to the standard should be proposed as reviewed repository patches. Do not silently overwrite an adopted policy.
