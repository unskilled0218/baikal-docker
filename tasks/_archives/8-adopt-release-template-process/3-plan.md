# plan

- [plan](#plan)
  - [scope](#scope)
  - [Preconditions](#preconditions)
  - [Implementation Plan](#implementation-plan)
    - [1. Adopt the reference scripts and settings](#1-adopt-the-reference-scripts-and-settings)
    - [2. Advance VERSION and README semantics](#2-advance-version-and-readme-semantics)
    - [3. Adopt the reference tests and keep Baïkal coverage](#3-adopt-the-reference-tests-and-keep-baikal-coverage)
    - [4. Adopt the reference operator documentation](#4-adopt-the-reference-operator-documentation)
    - [5. Verify locally without publication](#5-verify-locally-without-publication)
  - [Acceptance Criteria](#acceptance-criteria)
  - [Risks And Decisions](#risks-and-decisions)

## scope

Replace this project's divergent release tooling with the current `release-template` implementation, adopting schema 2: generated release notes from commit subjects, a `Prepare release v<version>` commit pushed to `main`, and an automatic next-minor `VERSION` bump after publication. Keep the Baïkal Dockerfile defaults, release history, token path, Compose `v0.2.0` deployment pin, and operator docs for deployment and legacy archives. Implementation publishes nothing.

Reference baseline: `https://git.lan/dev/release-template` at commit `507e85a0247723c836f8554216d41e1803673603` ("Start development of 0.11.0"). Its tree equals the stable `v0.10.0` tag plus a one-line `VERSION` bump, so pinning the commit is the reviewed baseline; do not track moving `main`. Both repositories use the same `container-release-bash/1` tag-annotation format, so existing published tags remain inspectable.

Decisions confirmed by the user for this task:

- **Full sync.** The reference scripts, tests, and docs become the new baseline. The project's extra hardening is superseded, not re-applied: daemon registry-security checks, builder driver trust evidence, protected-input index-flag/blob binding, and single-plugin pinning are removed with their tests. The maintained reference becomes the single upstream.
- **Finish task 7 first.** Task 7 (Baïkal `0.13.1`, `VERSION` `0.5.0`) is reviewed, merged, and published under the current schema-1 workflow before this task's branch starts.
- **Keep auto-install.** Publication may run the reference's privileged binfmt installer on the selected Docker host when a platform is missing.

## Preconditions

- Branch `7-update-baikal-0.13.1` (commit `2109f5d`) passes its code review and merges to `main`.
- The maintainer publishes `v0.5.0` with the current workflow. `docs/releases/0.5.0.md` is the manual note, and under schema 2 that pre-existing file would refuse a generated publication, hence the order.
- This task branches from merged `main` at `VERSION` `0.5.0`, notes pointer `docs/releases/0.5.0.md`.

## Implementation Plan

### 1. Adopt the reference scripts and settings

- Copy `scripts/release.sh`, `scripts/release-common.sh`, and `scripts/release-data.py` verbatim from the pinned reference. Do not re-apply superseded hardening.
- Rewrite only `scripts/release.json` for this project: `schema: 2`, `gitea: https://git.lan`, `repository: dev/baikal-docker`, `image: git.lan/dev/baikal-docker`, `username: dev`, `token_file: ~/.config/git/token`, `notes: docs/releases/0.5.0.md`, `platforms: ["linux/amd64", "linux/arm64"]`. The token path stays this project's documented convention (the reference sample uses `~/.config/token/git`); the dev Compose token bind is unchanged.
- Keep the existing `.gitignore` release-state ignores (`.template-operation.lock`, `.release-template/`, `.template-transaction/`) and the restrictive `.dockerignore` allowlist including `apache-baikal.conf` and `docker-entrypoint.sh`.

### 2. Advance VERSION and README semantics

- Set root `VERSION` to `0.6.0`: under schema 2 it identifies the next version to publish, whose notes will be generated from commits since `v0.5.0`. Do not create `docs/releases/0.6.0.md`; the publication's preparation commit writes it and refuses any pre-existing file at that path.
- Leave `scripts/release.json` `notes` at `docs/releases/0.5.0.md`: the pointer describes the last released version until publication updates it.
- Update `README.md`: drop the "Version X … see release notes" sentence convention; describe the workflow briefly (validate, then publish; notes generated per release; `VERSION` bumps automatically after publication; only the maintainer changes the major version) and keep the Baïkal `0.13.1` description and the unchanged `v0.2.0` deployment sentence. Keep the README short and link to docs.
- First publication after this task will push two metadata commits to `main` (`Prepare release v0.6.0`, then the `0.7.0` bump); publication now writes `main`, a workflow change from the current process.

### 3. Adopt the reference tests and keep Baïkal coverage

- Replace the whole `tests/` tree with the reference's: `tests/test_bash_release.py`, `tests/fixtures/bash_release_ports.py`, and `tests/__init__.py`, adapted to this project's settings and image names.
- In the test fixture setup that copies project inputs into disposable repositories, add `apache-baikal.conf` and `docker-entrypoint.sh` beside `Dockerfile`, `.dockerignore`, and `.gitignore`, because the Baïkal Dockerfile COPYs them.
- Re-add the Baïkal-specific boundary test from the current suite, unchanged in substance: Dockerfile defaults `0.13.1` and `c24875733394dcf4f2f95bb18dac0e9eacc4392082e1960f08122c18304ccd56`, checksum verification, `php:8.4-apache-bookworm`, `.dockerignore` allowlist, Compose pin `git.lan/dev/baikal-docker:v0.2.0`, ports, bind mounts, health check, and no Compose build arguments.
- Delete the superseded files: `tests/test_docker_boundary.py`, `tests/test_package_association.py`, `tests/test_release_https.py`, and fixtures `certificates.py` and `docker_selection.py`. Their targets (registry-security policy, driver trust, index flags, plugin pinning, real-TLS negatives) are removed with the old implementation; the reference suite covers package association, transport boundaries, plugins, and staging through its own contracts and documents live-TLS as unverified. This is the recorded cost of the full-sync decision, not a silent drop.
- Replace the old version-invariant test with the reference's: `VERSION` matches settings, `schema` is `2`, and the notes pointer matches `docs/releases/<released>.md`, independent of `VERSION`.

### 4. Adopt the reference operator documentation

- Rewrite `docs/release.md` as the short entry point to the adopted workflow and link the six reference docs, adapted to this project's targets and token path: `docs/bash-configuration.md`, `docs/release-process.md`, `docs/bash-publication.md`, `docs/platform-preparation.md`, `docs/image-usage.md`, and `docs/verification.md`. Adapted text names `dev/baikal-docker`, `git.lan/dev/baikal-docker`, and `~/.config/git/token`; emulation authorization for the release host is stated in `docs/platform-preparation.md`.
- Remove the superseded project-only docs `docs/release-configuration.md`, `docs/release-publication.md`, and `docs/package-association.md`; their surviving content lives in the adopted reference docs. Update every active link that pointed at them, including `docs/operations.md` and `docs/legacy-releases.md`.
- Update `docs/operations.md`: its maintainer paragraph points at the new build-and-release entry; the deployment digest guidance and `v0.2.0` default stay.
- Keep `docs/releases/0.3.0.md` through `docs/releases/0.5.0.md` unchanged, and keep `docs/legacy-releases.md`. Every new or restructured Markdown file keeps a contents list; headings keep anchors consistent.

### 5. Verify locally without publication

```sh
python3 -B -m unittest discover -s tests -v
for script in scripts/*.sh; do bash -n "$script"; done
./scripts/release.sh --help
./scripts/release.sh --validate
docker compose config --quiet
docker compose -f docker-compose.dev.yml config --quiet
git diff --check
```

- Docker CLI 29.10.1 and Compose v5.8.1 are available here, and the current builder already advertises `linux/amd64` and `linux/arm64`, so the auto-installer stays dormant in this environment.
- Re-run the Baïkal application smoke check: `docker build --pull --tag baikal-local:check .`, then a disposable container on an unused port without production bind mounts; `/admin/` must respond. Remove the container afterward.
- Never run no-argument `./scripts/release.sh` as a test. The first schema-2 publication of `0.6.0` is the maintainer's separate, authorized action; it pushes the preparation commit, publishes, verifies association, and pushes the `0.7.0` bump.
- Check documentation links, anchors, and contents lists; check that no active doc still invokes removed commands or mentions superseded safeguards as current.

## Acceptance Criteria

- `scripts/release.sh`, `scripts/release-common.sh`, and `scripts/release-data.py` byte-match the pinned reference commit; only `scripts/release.json` differs, holding this project's schema-2 settings and existing token path.
- `VERSION` is `0.6.0`, `README.md` describes the new workflow with no stale version sentence, the notes pointer stays `docs/releases/0.5.0.md`, and the schema-2 invariants pass in the adapted suite.
- The full adapted reference suite passes; Baïkal-specific assertions cover the `0.13.1` Dockerfile defaults/checksum, `.dockerignore`, Compose `v0.2.0` pin, ports, mounts, and health check; superseded test files and fixtures are gone.
- Documentation follows the reference structure with project-specific targets, links resolve, and `docs/releases/0.3.0.md`–`0.5.0.md`, `docs/operations.md` deployment guidance, `docs/legacy-releases.md`, and the Compose deployment pin are unchanged.
- `v0.5.0` was published before the implementation branch started; the implementation itself publishes nothing and pushes no `main` metadata.
- The auto-installed emulation path is documented as requiring release-host authorization; local verification records that the builder already advertises both platforms.

## Risks And Decisions

- Full sync removes real safeguards this project added after its own reviews: the removed checks must not be quietly re-added piecemeal, or the fork diverges again. Any future protection belongs upstream first; this plan records their removal as accepted.
- Old published tags use the same annotation format and stay inspectable, but changed script hashes do not adopt old publications; historical retries keep their original checkout, as both repos' docs already state.
- Schema 2 makes publication write to `main` (preparation commit and version bump). The remote must permit metadata pushes from the release account; a rejected bump after a verified publication is retryable without rollback.
- Ordering is load-bearing: `0.5.0` must publish under schema 1 before the flip, because a pre-existing notes path refuses generated publication. If task 7 slips, this task waits rather than deleting or regenerating `docs/releases/0.5.0.md`.
- The first `0.6.0` publication needs a full clone and commit subjects clean enough to become public release notes; the maintainer reviews subjects before publishing, and the preparation commit is refused if the notes path already exists.
- The privileged installer is a host-level trust decision, confirmed for this project's release host; it stays dormant while the builder advertises both platforms, and publication stops if installation or re-inspection fails.
- The reference's fake-transport tests do not prove live registry/TLS behavior, exactly as its `known limits` state; local verification does not authorize a live publication.
