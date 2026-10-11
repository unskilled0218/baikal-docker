# Implemented

## Changes

- Created branch `1-build-and-release` from `main`; the branch did not previously exist.
- Added executable `scripts/release.sh` with strict Bash handling and tracing disabled before reading secrets. Added `scripts/release.py` for standard-library JSON, URL validation, subprocess orchestration, and temporary-file management.
- Added version-tag, input, clean-worktree, dependency, origin-push-destination, remote-tag, and authenticated Forgejo preflight checks. Git push URL rewriting is resolved once, and repository identity is compared with API-advertised clone URLs before building.
- Added verified HTTPS requests with optional custom CA trust, disabled curl configuration, HTTPS protocol restrictions, bounded timeouts, private authentication headers, and separate transport and HTTP failures.
- Builds a Git archive of the captured commit with a sanitized Docker environment and frozen Compose configuration. Uses a unique temporary image reference, captures the immutable image ID, and assigns the configured local alias by ID. Cleanup removes only the temporary image reference.
- Creates an annotated tag at the captured commit, pushes only that explicit tag with automatic tag-following and force disabled, then creates and verifies the Forgejo release and its resolved tag commit. Stage-specific failure messages preserve publication state and explain recovery.
- Added README instructions for setup, token handling, CA and SSH trust, project versions, invocation, configuration isolation, verification, and partial-publication recovery.
- Added `tests/test_release.py` using disposable Git repositories, a local HTTPS fixture signed by a temporary CA, real curl, and controlled fake Docker. Added Python cache exclusions to `.gitignore` so running tests does not dirty the release worktree.

## Version

No existing Docker-project version file, release tags, or independent release convention existed. Added `VERSION` with `0.1.0` and documented semantic versioning with `v`-prefixed tags. The existing Compose image tag identifies the bundled Baïkal version, so it remains `baikal-local:0.12.1`; Dockerfile arguments and checksum verification remain the build source of truth.

## Verification

- `bash -n scripts/release.sh`: passed.
- `python3 -m unittest discover -s tests`: passed, 28 tests.
- `git diff --check`: passed.
- `./scripts/release.sh --help`: passed.
- Tests verify source capture, annotated tag commits, build/push/API ordering, release payload and URL, immutable image provenance despite an overwritten alias, temporary-header cleanup, credentials excluded from Docker environments and curl arguments, and ignored persistent data.
- Failure coverage includes build and alias failures, push rejection, failed release creation, existing local/remote tags and releases, inaccessible Git remotes, invalid inputs, dirty source, absent CA files, authentication errors, unexpected API statuses, redirects, destination mismatches, multiple push URLs, unexpected returned tags, invalid release URLs, resolved-commit mismatches, and cleanup failures.
- TLS checks prove supplied CA trust works, untrusted certificates fail despite a hostile `.curlrc`, and trusted certificates with the wrong hostname fail before publication. Transport normalization checks cover equivalent SCP/SSH syntax and host, user, port, and case-sensitive path mismatches. Git checks cover separate fetch/push URLs, push URL rewriting, relative local remotes from outside the repository, and inherited `push.followTags`.
- `docker info`: passed; Docker daemon access is available.
- `docker compose build baikal`: blocked because the Docker Compose v2 plugin is absent. Actual output: `docker: 'compose' is not a docker command.` The user must install the Compose v2 plugin, then run the documented real build. No system installation was performed.
- Live Forgejo release verification was not run because no explicitly authorized disposable Forgejo repository, token, and CA configuration were supplied. Fixture releases use local disposable repositories only.

## Implementation decisions

The Bash entry point delegates orchestration to a focused Python helper rather than embedding Python fragments throughout shell logic. This keeps JSON handling, URL normalization, and stage-aware cleanup in one place without introducing dependencies beyond the planned Python standard library.

Real Docker-image and live Forgejo integration verification remain pending the prerequisites above; all available automated checks pass.

## Follow-up: Use the connected project repository

Removed `FORGEJO_URL` and `FORGEJO_REPOSITORY` inputs. The release command now derives the Forgejo HTTPS address and repository from the single effective `origin` push URL, including Git push URL rewriting. The project's `ssh://git@git.lan/dev/baikal-docker.git` selects `https://git.lan` and `dev/baikal-docker`. SSH remotes use HTTPS port 443 independently of their SSH port; HTTPS remotes preserve their HTTPS port and base path. Repository identity checks and custom CA trust remain enabled. Filesystem remotes cannot identify a Forgejo server and are now rejected.

Updated help and README invocation. Adapted the disposable integration fixture to advertise an HTTPS origin, with a narrow Git wrapper routing tag lookup and push operations to the local bare repository. Git configuration discovery and URL rewriting still use real Git. Added focused inference tests for the project's SSH URL, SCP syntax, SSH ports, HTTPS base paths and ports, and invalid origin paths.

Verification: `bash -n scripts/release.sh`, `python3 -m unittest discover -s tests` (30 tests), and `git diff --check` passed. Real Docker and live Forgejo verification retain the prerequisites recorded above.

## Follow-up: Use a .crt CA certificate

Updated the documented `FORGEJO_CA_CERT` path to `/path/to/forgejo-ca.crt` and clarified that the file contains a PEM-encoded CA certificate or bundle. Updated command help and the real-curl TLS fixture to use `ca.crt`. Certificate handling already accepts `.crt` paths without extension-specific restrictions.

Verification: `python3 -m unittest discover -s tests` (30 tests) and `git diff --check` passed.

## Follow-up: Read the token from its configuration file

Updated the README invocation to use `FORGEJO_TOKEN="$(<"$HOME/.config/forgejo/forgejo-token")"`, followed by the existing export. Replaced the interactive token prompt with the requested Bash file read.
