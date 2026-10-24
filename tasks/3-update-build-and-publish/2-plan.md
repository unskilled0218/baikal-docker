# plan

- [plan](#plan)
  - [scope](#scope)
  - [Implementation Plan](#implementation-plan)
    - [1. Adopt a fixed reference and explicit settings](#1-adopt-a-fixed-reference-and-explicit-settings)
    - [2. Make the Baïkal Dockerfile the build source of truth](#2-make-the-baïkal-dockerfile-the-build-source-of-truth)
    - [3. Replace release orchestration and close reference warnings](#3-replace-release-orchestration-and-close-reference-warnings)
    - [4. Replace legacy tests with current workflow coverage](#4-replace-legacy-tests-with-current-workflow-coverage)
    - [5. Update operator documentation and version metadata](#5-update-operator-documentation-and-version-metadata)
    - [6. Verify without production publication](#6-verify-without-production-publication)
  - [Acceptance Criteria](#acceptance-criteria)
  - [Risks And Decisions](#risks-and-decisions)

## scope

Replace the Python-led, Compose-driven release process with the current Bash-first workflow from https://git.lan/dev/container-release-template. Preserve the Baïkal application, verified upstream download, Apache/PHP behavior, persistent paths, and AMD64/ARM64 support. This task changes release tooling, its tests, build configuration, and related documentation; it does not deploy or publish anything during implementation.

The current project uses `scripts/release.sh` to invoke `scripts/release.py`, builds each architecture through Compose, exports image archives, publishes versioned image indexes, and supports destructive re-release operations. The reference instead builds one multi-platform image directly from a committed Dockerfile snapshot, records immutable identity in an annotated Git tag, promotes its digest to `latest`, and creates a notes-only release.

## Implementation Plan

### 1. Adopt a fixed reference and explicit settings

- Use reference commit `1d051b36888fd64d9bfcd49e8e09f504943b6a1a` as the reviewed baseline, not moving `main`. Record its URL and local deviations in release documentation. Do not copy its Hello World Dockerfile, task history, or project identity.
- Adopt `scripts/release.sh`, `scripts/release-common.sh`, and `scripts/release-data.py`, with the targeted corrections below. Remove the superseded `scripts/release.py` and `scripts/release_support.py` after migrating relevant safeguards and tests.
- Add schema-1 `scripts/release.json` with `gitea: https://git.lan`, `repository: dev/baikal-docker`, `image: git.lan/dev/baikal-docker`, configured login `dev`, token path `~/.config/git/token`, notes path `docs/releases/0.3.0.md`, and both supported platforms. Confirm the login is the intended account before any future publication; do not derive it from Git's display name.
- Retain strict JSON fields, same-host/owner checks, safe regular-file paths, notes validation, token permissions, and clean, already-pushed `main` checks against effective origin fetch/push destinations.
- Add reference runtime-state ignores for `.template-operation.lock`, `.release-template/`, and `.template-transaction/`. Preserve existing data, backup, cache, and `dist/` exclusions; do not delete prior artifacts or task history.

### 2. Make the Baïkal Dockerfile the build source of truth

- Set Dockerfile defaults for `BAIKAL_VERSION=0.12.1` and `BAIKAL_SHA256=0449abb72b151d39d9c08c63cb83a05d9e9adb065b1165ef6786b0b6a13d203c`. Preserve checksum verification, PHP 8.4/Apache, extension checks, entrypoint, document root, and application directories.
- Remove duplicated build arguments from `docker-compose.yml`; retain its local build context so local builds use the same defaults. Keep ports, persistent bind mounts, health checks, and startup behavior unchanged.
- Preserve the restrictive `.dockerignore` allowlist for `Dockerfile`, `apache-baikal.conf`, and `docker-entrypoint.sh`. Publication must build the captured committed snapshot, never live application data or ambient Compose settings.
- Keep the currently deployed `v0.2.0` Compose image reference until an explicitly authorized deployment update. The new publisher does not create `image:v0.3.0`; document selecting the published immutable digest for future deployments rather than inventing a versioned registry alias or silently switching users to `latest`.

### 3. Replace release orchestration and close reference warnings

- Support only no-argument publication, `--validate`, and `--help`. Reject old tags, `--build-only`, `--rerelease`, and extra arguments before credentials or side effects. Local build instructions use Docker/Compose separately.
- Preserve reference sequencing: local validation and checkout lock; builder/source checks; private credential setup; complete bounded inventories; capture predecessor; verify or build release-specific staging; verify platform manifests and labels; publish the exact annotated tag without force; promote the verified digest to `latest`; create the committed notes-only release; freshly verify all results.
- Preserve bounded I/O, strict response parsing, same-origin registry authentication, enabled HTTPS checks, source/config/script identity checks, temporary credential cleanup, and private Docker authentication without inherited registry helpers. Use standard trust configuration; explicitly document removal of `FORGEJO_TOKEN` and `FORGEJO_CA_CERT` as supported release interfaces.
- Fix reference warning N1 with a one-way in-process promotion-confirmed state. Before promotion, guards may accept the captured predecessor or prepared digest. After promotion is confirmed, every subsequent write guard must require exactly the prepared digest. Reversion to the predecessor, disappearance, foreign aliases, or unreadable evidence must prevent release creation without rollback.
- Fix reference warning N2 by preserving native Buildx plugin selection across private `DOCKER_CONFIG` replacement. Identify the selected plugin before credential isolation, expose that same executable through the private Docker configuration without importing authentication/helper settings, and verify its identity/availability after isolation before registry writes. Fail closed if equivalent selection cannot be established; never silently select a different system plugin.
- Keep explicit Docker context precedence, host-only connection settings, TLS metadata, relative-path semantics, and original Buildx state. Do not create privileged builders or install emulation.
- Preserve completed-release verification without build or staging lookup, matching staging reuse for fresh retries, refusal of ambiguous tag-only/release-only startup states, and reconciliation of the running invocation's own lost responses. Do not retain automatic repair, archive uploads, package reassignment, cleanup, deletion, or destructive re-release behavior.

### 4. Replace legacy tests with current workflow coverage

- Adapt the pinned reference's `tests/test_bash_release.py`, `tests/fixtures/bash_release_ports.py`, and package setup to this project's settings. Replace `tests/test_release.py` only after mapping its still-relevant source, destination, credential, platform, and TLS assertions to the new boundaries; archive-export and re-release assertions are obsolete, not migration requirements.
- Cover local-only validation, no-argument publication, unsupported arguments, wrong repository/image scope, malformed configuration, unsafe token files, dirty/unpushed/non-main source, remote rewrites, incomplete inventories, wrong labels/platforms, bounded-output failures, and secret-free diagnostics.
- Cover fresh publication, matching staging reuse, completed verification, ambiguous partial states, lost responses, tag disappearance/replacement, alias conflicts, exact release notes, and absence of remote deletion, attachment, package-linking, and force-push requests.
- Add N1 regression cases where `latest` reverts to the captured predecessor after successful promotion, including immediately before release POST; assert no POST occurs. Include missing, foreign, and failed-read variants.
- Add N2 cases with Buildx installed only in the original Docker config, a competing system plugin, changed/missing executable evidence, explicit and implicit contexts, and host-only connection settings. Use a real Docker CLI plugin-discovery probe when available, without a daemon; fake command ports alone do not prove native discovery.
- Add Baïkal-specific assertions for Dockerfile defaults/checksum, allowed build inputs, snapshot isolation from ignored secrets/data, OCI labels, and unchanged Compose storage/ports/health checks. Keep TLS tests against the actual new HTTP boundaries where feasible; do not claim fake fixtures prove daemon trust or runtime execution.

### 5. Update operator documentation and version metadata

- Set root `VERSION` to `0.3.0` for the breaking release-interface change, independently of Baïkal's `0.12.1`. Add `docs/releases/0.3.0.md` beginning exactly `# Release v0.3.0`, with plain project updates rather than generated identity metadata.
- Keep `README.md` short. Refresh its release link descriptions and remove claims that future releases provide downloadable archives or versioned registry tags.
- Rewrite `docs/release.md` as the short release entry point. Add focused configuration, publication/recovery, and verification documents, adapting the reference to Baïkal. Include a table of contents for every heading in each created Markdown file.
- Explain the new token path and `GIT_TOKEN` path override, optional `GIT_USERNAME`, required tools and CA trust, clean pushed main requirement, `--validate`, no-argument publication, immutable digest pulls, mutable `latest`, retry refusals, external writer serialization, and manual review of partial publication.
- Preserve access to historical archive-loading instructions, clearly marked as applying only to existing legacy releases. Explain that old tags/releases remain untouched and are not adopted as current-format transactions.
- Update `docs/operations.md` to locate Baïkal version/checksum changes in the Dockerfile and keep backups and deployment updates explicit. Update the existing development Compose token bind to the new private path without writing or reading token contents.

### 6. Verify without production publication

- Run `python3 -B -m unittest discover -s tests -v`, `bash -n` for every release shell file, `./scripts/release.sh --help`, `./scripts/release.sh --validate`, and `git diff --check`. Check `docker compose config` when Docker Compose is available.
- Confirm validation needs no token, network, Docker invocation, lock, or temporary state. Check documentation links, heading anchors, version/notes agreement, and that active instructions no longer invoke removed commands.
- If Docker and a suitable builder are available, build both architectures without pushing and run disposable PHP extension/autoload and Apache `/admin/` smoke checks where executable. Use no production mounts and do not start the normal application service. Report unavailable ARM64 execution or plugin-discovery checks explicitly.
- Never run no-argument publication against `git.lan/dev/baikal-docker` as a test. Live publication requires separate authorization, a clean pushed commit, trusted endpoints, appropriate credentials, and an agreed target/version.

## Acceptance Criteria

- The reviewed reference commit and intentional deviations are documented; all configured targets name Baïkal, not the template.
- Direct snapshot builds retain the current checksummed Baïkal application and support AMD64/ARM64 without Compose interpolation or production mounts.
- `--validate` is strictly local and credential-free; old CLI forms fail before side effects.
- The new release path publishes verified staging content, a deterministic annotated Git tag, `latest`, and a notes-only release, with no archives, force updates, deletion, or package reassignment.
- Both reference warnings have regression tests; promotion-confirmed guards reject predecessor rollback, and isolated Docker auth cannot silently lose or replace Buildx.
- Completed retries are read-only; ambiguous startup states stop without repair. Historical releases and the current deployed Compose image remain unchanged.
- Automated tests and available local checks pass. Missing tools and untested live/runtime behavior are recorded rather than reported as verified.
- Documentation, `VERSION`, settings, release notes, and development credential mounts agree. Implementation does not publish, deploy, access token contents unnecessarily, or modify persistent application data.

## Risks And Decisions

- This intentionally breaks the old publication CLI and artifact contract. Keeping both engines would preserve conflicting ownership/retry rules, so only the new workflow remains supported.
- The reference explicitly reports unresolved N1 and N2 warnings. Adoption must include the narrow fixes and their tests; copying the baseline unchanged is not publication-ready.
- Moving configuration from Compose to Dockerfile defaults avoids expanding the reference's strict settings schema with application-specific build arguments. Application and base-image upgrades are out of scope.
- New releases expose an immutable digest plus mutable `latest`, not `v<version>` registry aliases. Preserve current deployment selection and document explicit digest upgrades to avoid unplanned Baïkal migrations.
- Cross-service publication remains non-atomic, and checkout locks do not serialize other writers. Do not add rollback or broad retry authority to disguise partial states.
- Package visibility in a repository's Packages tab is not guaranteed by pullability. Any association change requires separate authorization; this workflow does not reassign packages.
- Local fixtures cannot certify production API compatibility, daemon trust, native ARM64 execution, or actual publication. Request missing tools from the user; do not install system packages or privileged emulation.
