# Implementation results

- [Implementation results](#implementation-results)
  - [Changes](#changes)
  - [Verification](#verification)
  - [Deviations from the plan](#deviations-from-the-plan)
  - [Evidence limits](#evidence-limits)

## Changes

- Implemented on branch `8-adopt-release-template-process`, created from `main` at `5d95a89`.
- Replaced `scripts/release.sh`, `scripts/release-common.sh`, and `scripts/release-data.py` with the pinned reference versions from `release-template` commit `507e85a0247723c836f8554216d41e1803673603`. All three byte-match that commit.
- Rewrote `scripts/release.json` as schema 2 with the project target `dev/baikal-docker`, image `git.lan/dev/baikal-docker`, login `dev`, token path `~/.config/git/token`, and both required platforms.
- Set root `VERSION` to `0.6.0`, the next version to publish. The settings notes pointer remains `docs/releases/0.4.0.md`, the last released note present on this branch.
- Updated `README.md` for generated notes, automatic post-publication `VERSION` advancement, and the new registry-login and release-doc links.
- Replaced the test tree with the reference suite and fixture. Added `apache-baikal.conf`/`docker-entrypoint.sh` to fixture inputs and added a Baïkal boundary test for Dockerfile defaults/checksum, `.dockerignore`, Compose pin, ports, mounts, and health check.
- Removed the superseded tests and fixtures for docker boundaries, package association, and real HTTPS/TLS. Their safeguards are superseded by the full-sync decision.
- Adopted six reference operator guides: `bash-configuration.md`, `release-process.md`, `bash-publication.md`, `platform-preparation.md`, `image-usage.md`, and `verification.md`. Rewrote `docs/release.md` as the entry point and adapted targets, token path, image usage, and historical/live-limit wording.
- Removed `docs/release-configuration.md`, `docs/release-publication.md`, and `docs/package-association.md`; updated active links in the remaining guides and README.
- Added the missing trailing newline in `.gitignore` so the reference ignored-secret fixture behaves correctly.

## Verification

- Full suite: `python3 -B -m unittest discover -s tests -v` ran 137 tests in 817.642 seconds: all passed, no skips.
- Bash syntax checks, `release.sh --help`, `release.sh --validate`, default and development Compose configuration checks, Python compilation, and `git diff --check` passed.
- Markdown local-path and heading-anchor checks passed for `README.md` and all files under `docs/`.
- `docker build --pull --tag baikal-local:check .` passed checksum verification for Baïkal `0.12.1`.
- Disposable smoke container reached `/admin/` with a redirect to `/admin/install/` and final HTTP `200` (`Baïkal Maintenance`); the container was removed afterward without production mounts.
- `docker buildx inspect --bootstrap` advertises `linux/amd64`, `linux/amd64/v2`, `linux/amd64/v3`, and `linux/arm64`, so the emulation installer remains dormant here.
- No publication, registry login/push, deployment, metadata push, or Compose service start was performed.

## Deviations from the plan

- Task 7 had not been reviewed, merged, or published before this branch. The user chose to proceed without that precondition, so Baïkal remains `0.12.1` and no `0.5.0` note exists on this branch.
- Because `docs/releases/0.5.0.md` is absent, the notes pointer stays at `docs/releases/0.4.0.md` instead of the planned `0.5.0` path. `VERSION` remains `0.6.0` as planned.
- The Baïkal boundary test asserts the current `0.12.1` defaults and checksum, not the planned `0.13.1` values.
- The first schema-2 publication remains a maintainer action after the version/history ordering is resolved.

## Evidence limits

- The schema-2 preparation commit, generated notes, metadata pushes, and post-publication bump were exercised only through the fixture suite, not against the live repository.
- Only the local AMD64 image was built and smoke-tested; no ARM64 publication occurred.
- Privileged emulation installation was not run because the builder already advertises both platforms.
- The adopted reference tests model service behavior with fake Docker/curl ports; they do not certify live Gitea, registry, Docker, or TLS behavior.
