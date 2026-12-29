# Roadmap and design standard

Before scoping work, read the roadmap, north star, and relevant design notes.
Check the code, docs, architectural decision records (ADRs), and specs for
evidence of what exists and what maintainers have agreed to.

## Layout

- `ROADMAP.md` uses the level-two headings `## Now`, `## Next`, `## Later`,
  and `## Ideas & Explorations` in that order. Within each
  section, group items by actual repository area and link them to code, docs,
  ADRs, or specs. Mark unconfirmed bets with `[confirm]`. Leave sections empty
  when priorities are unknown. Never invent dates or commitments. Update the
  roadmap when work ships or priorities shift.
- `docs/north-star.md` gives readers the purpose and vision, a map of domains
  or areas, core architectural bets and principles, and non-goals. Explain
  how the roadmap and design notes lead to ADRs, specs, tests, and code.
  Link to settled ADRs and specs. Keep it to one or two pages. Choose headings
  that fit the repository.
- `docs/design/README.md` explains how to name notes, what each status means,
  and where open design work ends and settled ADRs begin. Copy
  [`docs/design/_template.md`](../templates/roadmap-design/docs/design/_template.md)
  to `NNN-short-title.md` in the same directory.
  Use three digits and a lowercase, hyphenated title, such as
  `001-type-system-direction.md`. Declare one status per note, either on a
  line such as `Status: Idea` or on the first non-empty line under `## Status`.
- Link to the roadmap, north star, and design directory from `README.md`.
  Include the **Roadmap, North Star, and Design Notes** section in `AGENTS.md`
  so coding tools follow the same conventions.

## From idea to code

1. Capture a direction in **Ideas & Explorations** or start a design note
   with status **Idea**. Use **Exploring** while comparing options and
   trade-offs.
2. Mark the note **Ready to Spec** when the preferred direction and acceptance
   criteria are clear.
3. When maintainers settle the architectural decision, record it in an ADR.
   Link to the ADR from the note and mark it **Adopted**. If maintainers drop
   the direction, mark it **Parked** and record why.
4. Turn the decision into fine-grained specs, tests, and code. Link to the
   settled material from the note without duplicating it.

Use plain, public-safe Markdown. Omit private tracker IDs and links,
internal-only paths, references to authoring tools or their vendors, and
automation branding.

## Set up a repository

From this checkout, copy the missing files from the
[starter directory](../templates/roadmap-design/) into the target repository.
Merge the conventions into any files that already exist.

```sh
target=../your-repository
starter=templates/roadmap-design
mkdir -p "$target/docs/design"
cp -n "$starter/ROADMAP.md" "$target/"
cp -n "$starter/docs/north-star.md" "$target/docs/"
cp -n "$starter/docs/design/"*.md "$target/docs/design/"
```

Merge the [README pointer](../templates/roadmap-design/README-pointer.md)
and [AGENTS section](../templates/roadmap-design/AGENTS-roadmap-section.md)
into their respective root files. Replace prompts with repository facts.

## Validate

Run the [validator](../scripts/validate-roadmap-design.ps1) with PowerShell 7.
The repository root defaults to the current directory.

```sh
pwsh -NoProfile -File scripts/validate-roadmap-design.ps1 "$target"
git -C "$target" diff --check
```

Missing files, incorrect roadmap sections, invalid or missing note statuses,
and broken relative links fail validation. The validator checks local paths
and simple Markdown heading anchors, skipping fenced code and external links.
It warns about unexpected note names and north stars over 120 lines.
Use `-Strict` to fail on warnings. Review content, public suitability, and
links in other files before submitting changes.

For CI, add these steps after checking out the target repository in a job
with `contents: read`. Replace `FULL_COMMIT_SHA` with a reviewed commit from
this repository.

```yaml
- name: Check out the standard
  uses: actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683
  with:
    repository: incursa/public-workflows
    ref: FULL_COMMIT_SHA
    path: public-workflows
    persist-credentials: false

- name: Validate roadmap and design
  shell: pwsh
  run: pwsh -NoProfile -File public-workflows/scripts/validate-roadmap-design.ps1
```
