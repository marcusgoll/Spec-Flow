# Contributing

Thanks for helping improve the Spec-Flow Workflow Kit! This project documents a reproducible Claude workflow, so clarity and traceability matter.

## Local Setup

1. Install PowerShell 7.3 or later.
2. Copy `.claude/settings.example.json` to `.claude/settings.local.json` and tailor the `allow` list.
3. Run `pwsh -NoProfile -File .spec-flow/scripts/powershell/check-prerequisites.ps1 -Json` to confirm the environment.
4. Create a feature sandbox via `pwsh -NoProfile -File .spec-flow/scripts/powershell/create-new-feature.ps1 -Name "your-feature"` if you want a sample spec tree.

## Branching & Commits

- Use feature branches named `feat/NNN-description` or `docs/NNN-description`.
- Follow Conventional Commits (`feat`, `fix`, `docs`, `chore`, `refactor`, `test`). Keep subjects under 75 characters and imperative (for example, `docs: add spec-flow launch guide`).
- Squash commits locally if they do not tell a meaningful story.

## Pull Request Checklist

- Provide a short summary plus screenshots or excerpts for documentation/template changes.
- List validation commands (for example, `pwsh -File .spec-flow/scripts/powershell/check-prerequisites.ps1 -Json`).
- Flag breaking changes or workflow changes explicitly.
- Request review from another maintainer before merging.

### Review formatting proposals

The Auto-Fix job can attach a `format-<head SHA>-<attempt>` artifact for changed Markdown,
JSON and PowerShell files. It leaves the branch untouched. For a manual run, supply the full
base commit SHA. Draft pull requests skip the job.

Treat `format.patch` as untrusted input from the pull request. Check the base, head and run
in the job summary. Review every change. In a clean checkout at that head, run
`git apply --check format.patch`. Apply only reviewed changes, then repeat the normal tests
and review. Request a fresh patch if either revision moves.

## Coding Standards

- Markdown: sentence-case headings, 100-character wrap target, bullet lists for checklists.
- PowerShell: four-space indentation, `Verb-Noun` functions, comment-based help, no aliases in scripts.
- Keep new assets ASCII unless a template already uses Unicode.

## Testing

- Prefer deterministic tests with Pester 5. Place suites under `tests/` and document `Invoke-Pester` commands.
- For scripts that touch the filesystem, support `-WhatIf` or dry-run flags when feasible.

## Release Process

**Automated via `/release` command:**

1. Run `/release` from main branch with clean working tree
2. The command handles:
   - Conventional commit analysis for version bump (MAJOR.MINOR.PATCH)
   - CHANGELOG.md updates
   - Git tags (vMAJOR.MINOR.PATCH)
   - GitHub release creation
   - npm publishing (requires NPM_TOKEN)
   - Optional X announcement (with `--announce` flag)

**Manual release process (if needed):**

1. Update `CHANGELOG.md` with notable changes
2. Tag releases as `vMAJOR.MINOR.PATCH` after merge
3. Publish a short thread on X.com summarizing improvements using the #SpecFlow hashtag

**See**: [/release command documentation](.claude/commands/internal/release.md) for complete automation details

By contributing, you agree to abide by the `CODE_OF_CONDUCT.md`. Welcome aboard!
