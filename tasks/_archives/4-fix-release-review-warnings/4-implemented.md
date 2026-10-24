# Implementation results

- [Implementation results](#implementation-results)
  - [Changes](#changes)
  - [Verification](#verification)
  - [Plan deviation and limits](#plan-deviation-and-limits)

## Changes

- Implemented on the new branch `4-fix-release-review-warnings`. Root `VERSION`, README, release settings, and new notes agree at `0.3.1`; historical `0.3.0` notes are retained. The token default remains `~/.config/git/token` with configured login `dev` and the same supported overrides.
- Addressed W1 with bounded regular-blob equality for configuration, version, the three release scripts, and configured notes. A central script/input policy feeds both validation and identity hashes; parsing and hashing consume the same captured bytes. Protected `assume-unchanged`/`skip-worktree` flags are separately refused without changing the user's index.
- Added local committed-source validation before Docker preparation, kept builder checks before remote Git checks, and repeated source proof before credentials/login/build/tag/promotion/release boundaries. Authentication and registry/API reads consume the validated run-owned settings capture rather than new worktree edits. The annotation format and existing partial-state/alias/transport/plugin safeguards remain unchanged.
- Kept `--validate` file-only, credential-free, and usable outside Git. Its success is not publication-source proof. Added hidden-change cases for every protected input under both flags, flag-independent blob checks, bounds/type cases, captured-read/hash tests, frozen-auth/registry settings tests, later-phase refusals without rollback, and successful completed verification from a second clean checkout.
- Addressed W2 with a small Docker selector adapter that models the exercised context rules and explicit positional/flag builder selectors. A saved-builder conflict now exercises actual explicit pinning; disposable committed mutations removing build or promotion pins are detected at the wrong-builder boundary rather than passing or failing only at source validation.
- Added daemon-free native context conformance before/after credential-free isolation, including unset/empty/explicit default, environment/config-selected named contexts, competing host selection, and disposable TCP/TLS material. Shared temporary certificate generation with the real HTTPS suite instead of using another test class's lifecycle as a fixture API.
- Updated focused configuration, publication, and verification documentation and the concise release entry page. Baïkal version/checksum, Dockerfile, Compose deployment pin, Apache/entrypoint behavior, persistent paths, ports, and health checks are unchanged. No application rebuild was needed for these tooling/test changes.

## Verification

- Final full suite: `python3 -B -m unittest discover -s tests -v` passed all 113 tests in 902.000 seconds, with no skips. Output is captured in `/tmp/opencode/baikal-task4-final-tests.log`. Source and fixture files remained stable during this run, and verification completed before commit. The increased full-suite feedback time is recorded separately in the branch review.
- Targeted interface/data/security/native-plugin/native-context/selector/real-HTTPS run: all 43 tests passed in 5.382 seconds. Follow-up parsing/hash and captured-auth/registry settings tests both passed in 0.170 seconds.
- Publication and clean-checkout checks passed after the source/capture changes: fresh/completed staging behavior, native-equivalent host/context selection, and verification from another clean checkout. Earlier targeted runs also passed all protected-input/index-flag combinations, independent blob/type/bounds checks, hidden changes after login/build/promotion, outside-Git validation, and both missing-pin mutation checks; the final suite repeats them together.
- Native client used Docker CLI 29.9.2, build `a82e528`. Context tests used temporary configurations, generated CA/client material, nonexistent Unix sockets, and loopback TCP metadata without a daemon handshake. No real user certificates or tokens were used.
- Both Bash syntax checks, credential-free `--validate`, both Compose configuration checks, Python syntax parsing, version/settings/README/notes consistency, local Markdown links/anchors across nine files, and `git diff --check` passed. Help behavior passed the interface suite.

## Plan deviation and limits

- Native evidence corrected an additional assumption in the plan: on the exercised Docker CLI, `DOCKER_HOST` wins over an environment-only named `DOCKER_CONTEXT`, not just explicit default. An initial native conformance case failed because it expected the plan's named-context precedence; direct native metadata and nonexistent-socket probes confirmed host routing. An explicit `docker --context <name>` flag remains distinct and wins in the explicit-flag probe. Fixtures, tests, and documentation now describe the observed behavior; production routing was not changed to enforce the old assumption. Named contexts without a competing host and config-selected contexts still preserve their endpoint.
- These fixes target trusted-operator/index mistakes, not a malicious launcher or concurrent same-user filesystem tampering. Raw protected bytes must match Git; checkout filters/newline conversions are not normalized away. The existing public notes-body normalization remains separate.
- Native context metadata is not daemon TLS evidence or general Docker-version certification. Native negative daemon/BuildKit TLS, live Gitea/OCI publication, and broader independent-builder support remain outside this task. Unsupported/uninspectable builders are still refused; no privileged setup or emulation installation occurred.
- No real registry login, source/tag/image push, release creation, package reassignment, deployment, persistent-data change, user index-flag change, or historical transaction repair occurred. Git/index mutations, publication writes, credentials, and command mutations in tests were confined to disposable fixtures. Prior task reports/plans were not rewritten.
