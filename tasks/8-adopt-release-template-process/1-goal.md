# Goal

## Command

- update release process as reference: https://git.l.an/dev/release-template

## Goal

Align this project's release process with the current `release-template` implementation, adopting its Bash publication workflow, tests, and operator documentation where compatible, while preserving Baïkal-specific Dockerfile settings, release history, and the existing deployment pin.

## Suggestions

- Reference is currently `0.11.0` development with settings schema 2; this project still follows the older schema-1 process.
- Main differences: generated release notes from commit subjects, a preparation commit pushed to `main`, automatic next-minor `VERSION` bump after publication, and privileged emulation setup when a platform is missing.
- This is a large tooling and test change. Decide whether to migrate fully to schema 2 or retain schema-1 compatibility.
- Confirm that the release host may run the reference's privileged emulation installer.
- Preserve `docs/releases/0.5.0.md`, earlier release notes, and the Compose `v0.2.0` deployment pin.
- Branch `7-update-baikal-0.13.1` is still unmerged; merge or reorder it before implementing this task so release-version history stays consistent.
