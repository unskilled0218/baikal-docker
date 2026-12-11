# Implementation results

- [Implementation results](#implementation-results)
  - [Changes](#changes)
  - [Verification](#verification)
  - [Evidence limits](#evidence-limits)

## Changes

- Implemented on branch `7-update-baikal-0.13.1`, created from `45472e4`.
- Set Dockerfile defaults to `BAIKAL_VERSION=0.13.1` and `BAIKAL_SHA256=c24875733394dcf4f2f95bb18dac0e9eacc4392082e1960f08122c18304ccd56`. Checksum verification, PHP 8.4/Apache base, extension checks, entrypoint, and document root are unchanged.
- Updated `tests/test_bash_release.py` to assert the new version and checksum. Compose still pins `git.lan/dev/baikal-docker:v0.2.0` with unchanged ports, mounts, and health check.
- Advanced project `VERSION` to `0.5.0`, pointed `scripts/release.json` at `docs/releases/0.5.0.md`, and aligned `README.md` and `docs/release.md`.
- Added `docs/releases/0.5.0.md` covering the bundled `0.13.1` security/caching fixes, sabre/dav 4.7.1, the upstream SQLite backup warning, and the unchanged `v0.2.0` deployment pin.
- Fixed two pre-existing test-suite defects exposed by verification: added the missing trailing newline in `.gitignore`, and compared native TLS material filenames without depending on filesystem order in `tests/test_docker_boundary.py`.

## Verification

- Final full suite: `python3 -B -m unittest discover -s tests -v` ran 147 tests in 1444.706 seconds: all passed, no skips.
- Bash syntax, `release.sh --help`, `release.sh --validate`, default and development Compose configuration checks, Python compilation, and `git diff --check` passed.
- `docker build --pull --tag baikal-local:check .` passed. The build downloaded `baikal-0.13.1.zip`, verified the new SHA-256, and confirmed `vendor/autoload.php` with the existing extension checks.
- Disposable smoke container: `/admin/` returned `302` to `/admin/install/`, and following the redirect returned `200` with title `Baïkal Maintenance`. The container was removed afterward and used no production mounts.
- No publication, registry login/push, deployment, or Compose service start was performed.

## Evidence limits

- Only the local AMD64 image was built and smoke-tested. ARM64 build/publication remains for the release workflow.
- The default deployment remains on `v0.2.0`; upgrading requires explicit immutable-digest selection after a backup.
- The image was not tested against an existing configuration or database. The upstream `0.13.0` SQLite backup warning is documented but was not exercised.
