# Implementation results

- [Implementation results](#implementation-results)
  - [Changes](#changes)
  - [Verification](#verification)
  - [Compatibility and remaining limits](#compatibility-and-remaining-limits)

## Changes

- Implemented on new branch `3-update-build-and-publish`; project version is `0.3.0`, with matching README, configuration, and committed release notes. Baïkal remains `0.12.1` with the original verified SHA-256 and PHP 8.4/Apache application behavior.
- Adopted the Bash-first release scripts and fixtures from `container-release-template` commit `1d051b36888fd64d9bfcd49e8e09f504943b6a1a`. Added explicit Baïkal settings and removed the superseded Python engine and archive/re-release tests after migrating transport policy and recording the safeguard map in `docs/verification.md`.
- Moved Baïkal build-argument defaults into the Dockerfile and removed duplicated Compose arguments. Preserved `.dockerignore`, ports, persistent mounts, entrypoint, health checks, and the deployed `v0.2.0` image reference. No deployment was upgraded.
- Added local-only validation and no-argument publication of a snapshot-built AMD64/ARM64 image, deterministic annotated Git identity, verified digest promotion to `latest`, and a notes-only release. Old CLI options and explicit empty arguments are refused before side effects. Settings, script/source identity, bounded inventories, partial-state refusals, and completed read-only verification remain guarded.
- Fixed reference N1 with a one-way promotion-confirmed invariant. Later write guards refuse predecessor rollback, missing/foreign aliases, malformed evidence, and read failure before release POST.
- Fixed reference N2/review W2 by capturing authoritative native plugin selection and canonical path/content/file identity, exposing only that Buildx executable in private configuration, and rechecking selection before credential-bearing Docker operations. No version-string or system-plugin fallback grants authority.
- Addressed review W1 by retaining insecure registry/CIDR and unverifiable-daemon refusals, checking daemon transport and builder endpoint/driver/override evidence, capturing daemon identity, pinning the builder for build/promotion, and rechecking after isolation and before login/build/promotion. Independent builders with unprovable loaded trust are refused.
- Migrated the private token interface to `~/.config/git/token` with optional `GIT_TOKEN` path and `GIT_USERNAME` overrides. Updated the read-only development bind mount. No real token contents were read by verification.
- Replaced release documentation with focused configuration, publication/recovery, verification, and historical archive-loading pages. No updater, package reassignment, retention, remote deletion, archive attachment, or automatic rollback was added.

## Verification

- Full final suite: `python3 -B -m unittest discover -s tests -v` passed all 92 tests in 312.143 seconds, with no skips. Results are captured in `/tmp/opencode/baikal-final-hermetic-tests.log`. Publication fixtures use a numeric documentation-only address through fake command ports, avoiding any dependency on LAN DNS. The staging-reuse regression also passed separately after this fixture change.
- Targeted policy/native discovery/real HTTPS suites passed. The interim reference-suite run executed 79 tests; its only two failures were retired-file presence assertions before the old engine files were removed. Replacement daemon-security tests passed before removal.
- Real daemon-free discovery tests passed with Docker CLI 29.9.2. Disposable metadata-handshake plugins exercised preferred config-local selection, a competing original-config candidate, isolated selection, changed executable bytes, missing executable, and system-fallback identity rejection.
- Actual installed Buildx v0.38.1 passed credential-free native preflight and post-isolation rechecking against the running single-node native Docker builder. Captured plugin SHA-256: `c928ca76b5f4417029086635d8aa34145e6df2c4ab4b2727c6564c51bca47bd0`. This check performed no registry login or publication.
- Real curl HTTPS checks passed for trusted certificate acceptance, untrusted certificate refusal despite hostile `.curlrc`, trusted-CA/wrong-host refusal, and authenticated redirect refusal. Same-origin registry bearer policy is also covered by fixture tests.
- `docker buildx build --builder default --platform linux/amd64,linux/arm64 --provenance=false --tag baikal-local:task3 --load .` passed without pushing. Both architectures verified the upstream download checksum and PHP extension/autoload checks. The local image index is `sha256:4d6e1c23932494e8ca92bac73bc786e70a6fdc32f3cd6c8d61870160a767cac6`; it is a smoke-build result, not a published release identity.
- Disposable `docker run --rm --pull never --platform linux/<architecture>` checks passed for both AMD64 and ARM64: required PHP extensions and Baïkal autoload succeeded; Apache `/admin/` returned HTTP 302. No host ports or production bind mounts were used, and the temporary containers were removed. The local `baikal-local:task3` image remains available.
- `bash -n` passed for both release shell files. `--help` and credential-free `--validate` passed. Both production and development Compose configuration checks passed. Local Markdown links/anchors passed across README and seven documentation pages. `git diff --check` passed.

## Compatibility and remaining limits

- Only an already-running, single-node native `docker` builder with inspectable matching daemon trust is currently verified. `docker-container` cannot establish loaded configuration from a merely accessible file and is conservatively blocked, as allowed by the plan's fail-closed compatibility decision. Remote/Kubernetes drivers and builder overrides are unsupported. No privileged environment changes or emulation installation were performed.
- N2's required native client-discovery gate passed for the recorded local versions, not every Docker version. Future uninspectable plugin/transport configurations stop rather than silently broadening compatibility.
- Native negative daemon/BuildKit TLS scenarios were not exercised against a separate deliberately misconfigured daemon. Those refusals have simulated policy coverage; real curl TLS checks do not certify daemon trust. Live Gitea/OCI publication and package association were not tested or changed. Cross-service atomicity and distributed writer exclusion remain outside the command's guarantees.
- No production Git tag/source push, registry push, release creation, package reassignment, existing archive cleanup, or application deployment occurred. Git/HTTP publication writes in tests used only disposable fixtures. Before a separately authorized live publication, confirm the configured login, push the complete clean source to `main`, verify target permissions/trust, and serialize all writers.
