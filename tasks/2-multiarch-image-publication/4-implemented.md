# Implemented

## Changes

- Created new branch `2-multiarch-image-publication` from `main`; no existing branch was reused.
- Extended `scripts/release.py` to build `linux/amd64` and `linux/arm64` from one committed Git archive with frozen Compose configurations, a captured builder, unique staging references, and source/revision/version labels. Both builds and exports complete before any remote publication.
- Added registry preflight, token-user discovery, stdin-only login, secure daemon/CIDR checks, private Docker credentials with preserved selected context, and client CA wiring through `SSL_CERT_FILE`. A blank target auth entry prevents Docker's automatic native credential-store discovery; inherited credentials and helpers are not imported or modified.
- Added SHA-256-verified, architecture-named `.tar.gz` saves and `.tar.gz.sha256` files. Archive validation checks configuration, platform, provenance, saved reference, referenced members, content-addressed bytes, and uncompressed layer/rootfs digests, including legacy layer paths without content-addressed names. Producer engine IDs and saved configuration digests remain distinct.
- Added platform package pushes, runnable child selection from staging indexes with attestations, configuration-digest comparisons, digest-pinned multi-platform manifest assembly, final index verification, and verified Forgejo repository/package association.
- Extended the Forgejo adapter for JSON objects, JSON arrays, empty package-link success, multipart attachment uploads, and streamed same-origin binary downloads. Release creation records the source, platforms, engine/configuration/manifest/index identities, saved references, filenames, and compressed checksums. All four assets are listed, downloaded, and verified before success.
- Fixed repeated Git URL rewriting at the touched publication boundary with isolated local probe configuration and checks for both fetch and push resolution. Recheck the destination after package publication and before tag creation. Git subprocesses cannot be redirected by inherited worktree/index environment variables.
- Added stage-specific, bounded, redacted subprocess diagnostics and credential-free recovery files after attempted publication. Interruptions clean credential files/client configuration, preserve recovery assets, and remove only per-run local image references. Published objects are not automatically retried, deleted, or overwritten.
- Added `scripts/release_support.py` as a focused internal helper for subprocess diagnostics, streaming hashes, digest validation, and Docker archive validation. This keeps transport orchestration in `release.py` and archive/diagnostic details separate without adding dependencies or a framework.
- Updated `docs/release.md` and the README documentation link for prerequisites, registry and daemon trust, Packages pulls, portable archive loading, staging references, partial recovery, and verification.
- Updated project `VERSION` from `0.1.0` to `0.2.0`. Baïkal remains `0.12.1`, with the existing Dockerfile, checksum, and native Compose image alias unchanged.

## Automated verification

- `bash -n scripts/release.sh`: passed.
- `python3 -m unittest discover -s tests`: passed, 77 tests, approximately 280 seconds on the final full run. Focused real-client TLS/OCI assembly and Git rewrite checks also passed while developing the added cases.
- `git diff --check`: passed.
- `./scripts/release.sh --help`: passed with updated multiarchitecture publication usage.
- Integration tests run the actual entry point with disposable Git remotes, real curl, a local HTTPS Forgejo-shaped fixture, real multipart parsing, compressed archive/checksum bytes, and a controlled Docker implementation. They assert two-build/export ordering, immutable identities, registry index membership, package association, Git tag commits, all uploads/downloads, credentials, cleanup, and partial states.
- Failure coverage includes missing execution support, registry login/authentication and existing versions, both-platform build/export failures, wrong image platform, inspection/alias failures, compression/checksum failures, missing archive members, each package push, configuration mismatch, ambiguous indexes, final index push/verification, package linking, Git push, release creation, each of four asset uploads, HTTP 413, wrong attachment size/list shape, missing assets, corrupt downloads, and resolved tag mismatch.
- Real Git regressions verify chained rewrite rejection before API/build calls and rejection of a rewrite added after building/package publication. Copying an unrelated credential-bearing rewrite does not expose that credential in subprocess arguments. Existing fetch/push URL separation, normal rewriting, tag conflicts, and tag-following isolation remain covered.
- A controlled SIGTERM during package push confirms interruption reporting, credential configuration cleanup, credential-free recovery, and no Git publication.
- Consumer-load fixtures assign a different consumer engine ID while restoring the saved reference and configuration/platform/revision. Retagging through the saved reference succeeds independently of the producer ID. Classic-style producer IDs and staging indexes with attestations are covered separately.
- Real Docker CLI/Buildx registry inspection against a local HTTPS OCI-shaped fixture proves that the supplied `.crt` through `SSL_CERT_FILE` works, absent trust fails, and a trusted wrong-hostname certificate fails. Real `docker manifest create` also accepted the OCI runnable child and created its local manifest list without publishing it. The fixture uses a locally resolvable non-localhost hostname because Buildx treats `localhost` as a plain-HTTP registry. No daemon settings were modified for these checks.

## Real build and archive verification

Ran the new build/export stages against captured committed source `bd0b1f4731ed2b4d110578b6d1c12aa8eb66eace`, using test version labels `v0.2.0-verify`. This checks the new implementation against the committed Dockerfile/Compose inputs, which this task does not change. It did not create a Git tag, registry package, or Forgejo release.

- Both AMD64 and ARM64 builds passed the Dockerfile's upstream archive checksum, PHP extension, and vendor autoloader checks.
- Both compressed archives passed `sha256sum --check` and loaded successfully with real `docker image load` on the current containerd image store. Restored references retained their architecture and captured revision label.
- Both platform images passed separate PHP extension/autoloader runtime checks and ephemeral Apache admin requests, returning HTTP 302 before setup. The containers had no production bind mounts or published host ports and were removed after verification.
- Temporary image references and archive files were cleaned. The native configured alias remains available. No dependency installation, privileged builder setup, or production service start occurred.

### AMD64

- Producer/loaded engine ID: `sha256:4caa9dfbb9466ad6e49281bbd527d8269796d2ff0b4e8f73b41a430e64a442b6`.
- Configuration digest: `sha256:a3fc4efe20a168907c784e4b80cd88c83bc407edaf57ff20373cbd7d013e49f6`.
- Compressed archive SHA-256: `bb1e8534d7ed9f775921a5f1c0428f6e08a8a0b95fc343cc91dece7e68e92690`.

### ARM64

- Producer/loaded engine ID: `sha256:4722f5f75976447e1a3804f0638a7dcbd69798cbfb3daf26ace9ccca9055536d`.
- Configuration digest: `sha256:ddadda88b4584c7e49ecd99c5ce4533cb560138c9cdeb54b000eb50cee4eb342`.
- Compressed archive SHA-256: `d4eba012690a95193581c46010141636da0b34e4aaa06a08876c45d0281d36a5`.

## Remaining live verification prerequisites

- Production package/release publication was not run: this task does not supply an authorized disposable Forgejo namespace or authorize publishing a new production version. An authorized new version or disposable project, suitable user/repository/package scopes, attachment quota, and daemon registry CA trust are needed for that live check. Existing `v0.1.0` was not changed.
- Registry login/push, multi-platform index publication, package association, and release attachments pass the disposable orchestration fixture, but are not claimed as live-server results for this feature.
- Real cross-store loading on a classic Docker store remains unverified because the available daemon uses containerd. Its identity difference is covered by consumer-load fixtures, and real containerd archive loading passed.
- A real daemon-backed negative-TLS experiment requires a separate controlled daemon/registry trust environment. It was not provided or configured. Daemon security preflight has explicit insecure-entry, CIDR, missing-metadata, and remote-boundary tests; real Docker-client negative TLS checks passed independently.

## Implementation decisions

Python 3.11 or newer is now explicit because streaming `hashlib.file_digest` is used. The current raw/gzip saved-layer formats are supported; zstd-compressed saves fail explicitly before publication rather than requiring an undeclared decompression dependency. Unique remote staging tags are retained, while corresponding local temporary references are cleaned; the public version index uses immutable runnable child digests. Retained recovery directories contain only image artifacts and a credential-free state summary and may be removed by normal system temporary-file cleanup, so documentation advises copying needed files to durable storage.

The plan's "ephemeral Git remote configuration" uses a temporary bare repository with the effective URL rewrite rules copied into its private local configuration, rather than passed as command arguments that might contain unrelated Git credentials. Inspection showed that `git -c remote.<name>.url=... remote get-url <name>` alone does not recognize an otherwise unconfigured remote. The isolated probe preserves the intended second-resolution check without changing project Git configuration.

## Follow-up: Diagnose preflight HTTP 403

Read-only preflight diagnosis with the configured token confirmed that repository metadata and release-tag lookup succeed, then `GET /api/v1/user` returns HTTP 403. No build or publication occurred. The token must permit user-profile access, and the new workflow also needs package permissions. Forgejo 16 repository-specific tokens cannot grant either category.

Updated HTTP errors to name the failing endpoint and provide user/package scope hints for HTTP 403. Documented `read:user`, `write:repository`, and `write:package` with All-access token selection, replacement token storage, and environment refresh. Added a regression that checks the user endpoint, required scope, credential protection, and absence of publication.

Verification: the new token-scope test passed; both existing authentication tests passed; `git diff --check` passed. The user must update the stored token and export it again before retrying the live release.

## Follow-up: Use the Git-configured registry username

Replaced the profile API lookup with `git config --get user.name`, as requested. The current project's value is `dev`. Preflight rejects a missing value or display name that is not a valid Forgejo username, and the configured username must identify the token's account. Removed the user-profile scope hint and documented that `read:user` is no longer required. Repository and package permissions remain required; repository-specific tokens cannot publish Packages.

Verification: all three username-focused integration tests passed, including full publication orchestration with the profile endpoint configured to return HTTP 403, and missing/invalid usernames stopping before registry login. `git diff --check` passed. This supersedes the profile-permission requirement described in the preceding follow-up.

## Follow-up: Show release progress

Added immediate, elapsed-time progress logs on stderr for prerequisites, Git/source checks, Docker and registry login, HTTP request paths/statuses, both platform builds/exports, compression/checksums, package pushes/index publication, Git/release creation, asset uploads/downloads, final verification, and cleanup. Long-running subprocesses report the current stage every 15 seconds. Tokens, authentication headers, request/response bodies, and raw child output are not streamed into logs; messages use the existing redaction helper. Final release details remain on stdout.

Updated subprocess waiting to preserve stdin across progress timeouts and kill/wait for the child before interruption cleanup. Verification: both progress tests and the interruption test passed, then the full `python3 -m unittest discover -s tests` suite passed with 82 tests. `bash -n scripts/release.sh` and `git diff --check` passed.

## Follow-up: Rebuild existing versions locally

The user selected local rebuilding for existing versions. The same release command now detects an existing local Git tag and builds that tag's commit instead of rejecting it or substituting the current HEAD. A remote-only tag also selects local rebuilding; missing source objects are fetched from the checked Git destination without creating a local tag or writing FETCH_HEAD. Added explicit `--build-only` for a local tag or current HEAD without querying remote tags.

Local builds do not require Forgejo credentials, profile access, registry login, package checks, or publication. Builder/Compose checks remain active. Both local platform references are retained, the native alias is updated, and archives, checksum files, and a source/identity `build.json` summary are saved under a unique `dist/<tag>/<run>/` directory. Added `/dist/` to `.gitignore`. New-version publication retains its original workflow.

Verification: existing local-tag, existing remote-tag, missing remote-source fetch, token-free build-only, and progress cases passed. The full `python3 -m unittest discover -s tests` suite passed with 84 tests. `bash -n scripts/release.sh` and `git diff --check` passed. No existing production tag, package, or release was rewritten during this change.

## Follow-up: Confirm rebuilding and re-releasing

Existing versions now prompt in a terminal before rebuilding and re-releasing. The prompt names the tag and captured commit and explains replacement of the versioned package and matching release assets. Only `y` or `yes` enables re-release; other answers select local rebuilding. `--rerelease` requests the same confirmation when stdin is redirected, while `--build-only` suppresses it.

Confirmed re-release builds the original tagged commit, permits replacement of its package index, reuses matching Git tags without force or retargeting, updates existing release metadata with PATCH, and deletes/replaces only attachments whose names match the four generated artifacts. Unrelated attachments remain. Conflicting local/remote commits or a tag changed during rebuilding cause an error. Deleted/attempted assets are recorded in partial-publication recovery state.

Verification: all five re-release tests passed, then the full `python3 -m unittest discover -s tests` suite passed with 89 tests. Cases cover confirmation/default-local behavior, existing package/release replacement, preservation of the Git tag and unrelated attachments, conflicting tag commits, missing tags, and recovery after an asset replacement failure. The installed Forgejo schema confirms release PATCH returns HTTP 200. `bash -n scripts/release.sh` and `git diff --check` passed. No production re-release was executed during development.
