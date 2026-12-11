# plan

- [plan](#plan)
  - [scope](#scope)
  - [Implementation Plan](#implementation-plan)
    - [1. Update the Dockerfile defaults](#1-update-the-dockerfile-defaults)
    - [2. Update the version test](#2-update-the-version-test)
    - [3. Advance the project version to 0.5.0](#3-advance-the-project-version-to-050)
    - [4. Add the v0.5.0 release note](#4-add-the-v050-release-note)
    - [5. Verify locally without publication](#5-verify-locally-without-publication)
  - [Acceptance Criteria](#acceptance-criteria)
  - [Risks And Decisions](#risks-and-decisions)

## scope

Update the bundled Baïkal application from `0.12.1` to `0.13.1` in the committed Dockerfile defaults, advance the project version to `0.5.0` with matching tests and documentation, and verify with a local build and smoke test. Keep the Compose deployment pin, publication workflow, and runtime behavior unchanged. Implementation publishes nothing.

Facts verified during planning: the `0.13.1` release asset `baikal-0.13.1.zip` has SHA-256 `c24875733394dcf4f2f95bb18dac0e9eacc4392082e1960f08122c18304ccd56`; it unpacks to a top-level `baikal/` folder with `vendor/autoload.php`, `config/`, and `Specific/`; its vendor platform check requires PHP >= 8.2, satisfied by the image's PHP 8.4. Docker CLI 29.10.1 and Compose v5.8.1 are available locally.

## Implementation Plan

### 1. Update the Dockerfile defaults

- Set `ARG BAIKAL_VERSION=0.13.1` and `ARG BAIKAL_SHA256=c24875733394dcf4f2f95bb18dac0e9eacc4392082e1960f08122c18304ccd56`.
- Change nothing else in the Dockerfile: checksum verification, `php:8.4-apache-bookworm` base, extension checks, entrypoint, and document root stay. The archive layout matches the existing `test -f /release/baikal/vendor/autoload.php` probe.
- Leave `docker-compose.yml` exactly as is: the `git.lan/dev/baikal-docker:v0.2.0` pin, ports, bind mounts, and health check. No Compose build arguments.

### 2. Update the version test

- In `tests/test_bash_release.py`, update the two `ARG` assertions in `test_baikal_defaults_and_compose_deployment_are_preserved` to the new version and checksum. All other assertions in that test stay unchanged.

### 3. Advance the project version to 0.5.0

- Set root `VERSION` to `0.5.0`. Minor bump: new bundled content, no breaking project interface.
- In `scripts/release.json`, set `"notes": "docs/releases/0.5.0.md"`.
- In `README.md`, change the first paragraph to `0.13.1` and to `Version 0.5.0 ... see [release notes](docs/releases/0.5.0.md)`, keeping the unchanged-deployment sentence about the existing `v0.2.0` image.
- In `docs/release.md`, update the "Maintainer workflow" sentence that names the current version to describe `0.5.0`'s bundled Baïkal update; keep the workflow instructions and links. The historical feature attributions naming `0.4.0` in `docs/package-association.md`, `docs/release-publication.md`, and `docs/verification.md` stay unchanged.
- These five must agree, enforced by `release-data.py` and `test_root_version_drives_settings_readme_and_notes`: `VERSION`, the settings notes path, the notes heading, and the README version and notes link.

### 4. Add the v0.5.0 release note

- Create `docs/releases/0.5.0.md` beginning exactly `# Release v0.5.0`, with a contents list, following the existing release-note conventions.
- State the bundled update from `0.12.1` to `0.13.1`: upstream fixes CSRF deletion of users/calendars/address books, admin XSS through a dav URI, and stale js/css caching; it ships sabre/dav 4.7.1.
- Warn operators: upstream `0.13.0` asks for a backup before upgrading (SQLite calendar-sharing fix), and SQLite is this project's documented database.
- State the deployment consequence: the default Compose pin remains `v0.2.0`; upgrading is an explicit immutable-digest selection per [operations](../../docs/operations.md).
- Leave `docs/releases/0.3.0.md`, `0.3.1.md`, and `0.4.0.md` untouched.

### 5. Verify locally without publication

Run the checks from `docs/verification.md`:

```sh
python3 -B -m unittest discover -s tests -v
for script in scripts/*.sh; do bash -n "$script"; done
./scripts/release.sh --help
./scripts/release.sh --validate
docker compose config --quiet
docker compose -f docker-compose.dev.yml config --quiet
git diff --check
```

- Build the image locally with `docker build --pull --tag baikal-local:check .`; the build re-downloads the `0.13.1` asset and verifies the new SHA-256.
- Smoke-test with a disposable container from that tag on an unused host port, without production bind mounts: the admin page at `/admin/` must respond. Remove the container afterward. Do not start the normal Compose service.
- Never run no-argument `./scripts/release.sh` as a test. Live publication needs separate authorization, a clean pushed `main`, and credentials.

## Acceptance Criteria

- Dockerfile defaults and the matching test read `0.13.1` and `c24875733394dcf4f2f95bb18dac0e9eacc4392082e1960f08122c18304ccd56`; the full test suite passes.
- `VERSION`, `README.md`, `scripts/release.json`, and `docs/releases/0.5.0.md` agree at `0.5.0`, and the release-data notes-heading check passes.
- `docker-compose.yml` still pins `v0.2.0` with the same ports, mounts, and health check; historical release notes, old tags, and old releases are untouched.
- The local build passes checksum verification and the disposable smoke test reaches the admin page, or the missing environment is recorded as blocked.
- Implementation publishes nothing and changes no deployment.

## Risks And Decisions

- The command wrote `13.1`; the upstream tag and asset are `0.13.1`.
- PHP compatibility is unchanged: `0.13.1` requires PHP >= 8.2 and the image keeps PHP 8.4, so no base-image change is needed.
- The `0.13.0` backup warning is repeated for operators because this project documents SQLite, the affected default database.
- The asset checksum was verified during planning by downloading `baikal-0.13.1.zip` and running `sha256sum`; the Docker build re-verifies it independently.
- Project version `0.5.0` is a SemVer minor bump and stays independent of the bundled Baïkal version.
- If the local Docker build or smoke test cannot run, record it as blocked and ask the user; do not substitute fixture success for the real build.
