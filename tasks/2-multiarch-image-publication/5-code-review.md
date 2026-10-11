# Brooks-Lint Review

**Mode:** PR Review
**Scope:** All changes on `2-multiarch-image-publication` versus base branch `main`, from merge base `bd0b1f4731ed2b4d110578b6d1c12aa8eb66eace` through `d042e8b`: 4 commits, 8 files, 1,741 additions, and 180 deletions. Risk-focused sampling prioritizes credentials/transport, committed source, both-platform image identities, publication, recovery, local rebuilding, re-release replacement, and tests.
**Health Score:** 85/100
**Trend:** Stable at 85 over the last 4 PR Review records. The preceding score covers the pre-revision plan, so this is not a like-for-like implementation trend.

The ordinary AMD64/ARM64 publication path is verified, but private Docker configuration and error/recovery handling have three reproducible operational gaps.

## Reviewed changes

- `.gitignore`: generated local `dist/` artifacts.
- `README.md`: concise documentation link for packages and downloadable images.
- `VERSION`: project feature version `0.2.0`.
- `docs/release.md`: prerequisites, trust stores, Git-configured login, registry/asset publication, rebuilding, confirmation, recovery, and verification.
- `scripts/release.py`: multiarchitecture builds/exports, registry authentication and index publication, package association, typed API responses, attachment upload/download, Git URL checks, progress logging, local builds, and confirmed re-release.
- `scripts/release_support.py`: private subprocess output, redaction, heartbeat waiting, streamed hashes, and archive/configuration/rootfs validation.
- `tasks/2-multiarch-image-publication/4-implemented.md`: implementation and follow-up evidence.
- `tests/test_release.py`: disposable Git/API/registry fixtures, Docker simulation, real-client TLS/OCI inspection, source/identity/failure/confirmation checks.

Reviewed all four commits, including the Git username, progress, and rebuild/re-release changes. The goal, revised plan, and plan review provide context. Later user instructions supersede the profile lookup and immutable-version-only behavior. No `.brooks-lint.yaml` exists; balanced scoring and all risks apply. No generated files were skipped.

## Findings

### Warning

**R2: Change Propagation — Registry credential isolation changes implicit Docker daemon TLS paths**

Location: `scripts/release.py:373–396`; test boundary at `tests/test_release.py`'s `test_registry_config_does_not_modify_user_credentials` and default in-memory context fixture.

Symptom: Publication replaces `DOCKER_CONFIG` with a private directory and copies named-context metadata/TLS directories. For the default in-memory context, it copies neither the original configuration directory's `ca.pem`, `cert.pem`, and `key.pem` nor an explicit effective `DOCKER_CERT_PATH`. A caller using `DOCKER_TLS_VERIFY=1` and implicit certificate locations therefore loses those locations when registry authentication starts.

Source: The Pragmatic Programmer — Orthogonality; A Philosophy of Software Design — Information Hiding and Leakage. Changing the credential-store dimension must not silently change the daemon-connection dimension through shared configuration-directory defaults.

Consequence: Docker preflight can succeed with the original configuration, then registry login or daemon-backed image push fails against the same selected TLS daemon. The failure prevents a valid configured connection from publishing even though isolation was intended only to protect registry credentials.

Evidence: A review-only probe configured the default context, `DOCKER_TLS_VERIFY=1`, an original `DOCKER_CONFIG` containing transport certificate files, and no `DOCKER_CERT_PATH`. `configure_docker()` produced a publishing environment with a new directory, no explicit certificate path, and no copied transport files. Real Docker CLI initialization with that environment reported `unable to resolve docker endpoint: open <private-docker-auth-directory>/ca.pem: no such file or directory`, before attempting a connection to the disposable closed loopback endpoint.

Remedy: Capture and preserve the effective default-context certificate directory before replacing `DOCKER_CONFIG`, either through a pinned `DOCKER_CERT_PATH` or restricted copies of the required daemon transport files. Keep registry auths/credential helpers isolated. Add a default-context TLS regression alongside the existing named-context/explicit-environment behavior.

**R6: Domain Model Distortion — Recovery allocation failure transfers artifacts back to destructive cleanup**

Location: `scripts/release.py:708–724` and `scripts/release.py:753–775`; current recovery assumptions at `tests/test_release.py:897–918`.

Symptom: A partial publication calls `failure()`, which allocates a second temporary recovery directory and moves artifacts into it. If that allocation or a move fails, the outer handler prints a preservation warning and then exits the original `TemporaryDirectory` context, deleting any artifacts still inside it. Recovery success is therefore required to escape ordinary destructive cleanup, even though the objects are already needed for publication repair.

Source: Domain-Driven Design — invariant ownership and lifecycle; Code Complete — resource/error-handling discipline. Artifact ownership must change when publication begins, not only when a later recovery allocation happens to succeed.

Consequence: Disk/inode exhaustion or a recovery-directory permission failure after a package/tag/release side effect can destroy the only local copy of unuploaded archives/checksums and their provenance state. Rebuilding from mutable base-image tags does not guarantee the same bytes, so the documented recovery procedure can become unavailable precisely when it is needed.

Evidence: A controlled probe used the actual `main()` and `failure()` lifecycle with disposable artifacts and a simulated publication failure. Only recovery-directory `mkdtemp()` was made to raise `OSError(28, 'No space left on device')`. The command returned failure and printed the preservation warning, but the original artifact no longer existed after `main()` returned. No real publication was performed.

Remedy: Retain the original artifact directory on recovery I/O failure, after explicitly removing authentication headers/client configuration and unrelated temporary state. Allocate recovery ownership/state before the first remote side effect where possible, and never let unsuccessful relocation authorize deletion of the originals. Add failure tests for recovery allocation, movement, state writing, and interruption, checking credential cleanup and continued artifact availability.

**R1: Cognitive Overload — Python I/O failures lose errno and actionable cause**

Location: `scripts/release.py:765–769`, with new I/O in context copying, archive compression/checksums, local output saving, and recovery handling.

Symptom: The broad exception handler reports every non-`ReleaseError`, including `OSError`, as `Invalid configuration, archive, or tool response.` It discards errno, the operation's I/O category, and safe path context. The branch improves subprocess errors, but the new large-file and client-configuration operations still enter this generic path.

Source: Code Complete — defensive programming and error-handling discipline; A Philosophy of Software Design — callers need enough failure information to act without reconstructing hidden implementation details.

Consequence: Users cannot distinguish full disks, denied permissions, missing certificate/context files, broken archives, or malformed JSON from the reported cause. They must rerun internal operations or instrument the script, adding avoidable recovery/debugging effort despite the new progress logs.

Evidence: A review-only probe injected `OSError(28, 'No space left on device')` into the actual entry point. It returned `Release failed during preflight: Invalid configuration, archive, or tool response.` without the disk-space cause. Existing compression tests confirm that I/O exceptions can arise in the added export path but do not exercise useful top-level classification.

Remedy: Classify `OSError` separately and retain safe errno categories such as disk full, permission denied, and missing file, plus bounded redacted operation/path context. Keep malformed configuration/archive/JSON categories distinct without dumping response bodies or credential files. Add entry-point regressions asserting useful categories and token redaction, not just nonzero exit status.

## Quick Test Check

The changed behavior has substantial scenario coverage. Tests verify actual disposable Git state, source capture, archive/checksum bytes, publication ordering, image identities, re-release preservation/replacement rules, credentials, interruption, and partial states. Real curl and Docker-client HTTPS/OCI checks provide transport evidence beyond the Docker simulation.

The fake and wrapper setup is large but justified for nondeterministic external tools; behavior/state assertions go beyond mock-call wiring. Multiple assertions describe coherent scenarios and unittest locations show what failed, so assertion count alone is not Test Obscurity. The missing default-context TLS and failed-recovery-I/O scenarios are included in the corresponding findings rather than counted again as separate coverage warnings.

## Verification And Context

- `bash -n scripts/release.sh`: passed during this review.
- `python3 -m unittest discover -s tests -k rerelease`: passed during this review, 5 tests.
- `python3 -m unittest discover -s tests -k registry`: passed during this review, 5 tests, including real-client TLS/OCI cases.
- `git diff --check`: passed before adding the review documents.
- Review-only probes confirmed default-context certificate loss, original recovery artifact deletion on recovery allocation failure, and generic masking of Python I/O errors. They used temporary files/mocks and a closed loopback endpoint, without changing implementation or publishing objects.
- The full 89-test suite passed before the reviewed commit. It was not rerun here because the implementation has not changed; focused cases and additional probes address this review's concerns.
- Earlier task verification built and loaded real AMD64/ARM64 archives and passed both-platform PHP/autoloader and Apache checks. Read-only live support checks also confirmed `git.lan/dev/baikal-docker:v0.2.0` exists, has AMD64 and ARM64 descriptors, is linked to `dev/baikal-docker`, and has four image/checksum release assets. These are prior task-session results, not new publications during this review.
- No implementation fixes, production re-releases, registry mutations, tag rewrites, or dependency installations occurred during this review.

## Summary

Preserve the selected daemon's effective transport configuration and artifact ownership first, then improve Python I/O error classification. The core publication path and user-requested rebuilding/re-release behavior are verified; the remaining issues concern configuration interoperability and failure recovery rather than missing architecture support or package publication.

The branch exceeds 500 changed lines, increasing review/change-propagation cost, but its eight files belong to one cohesive release workflow. R3 and R4 produced no additional supported findings; direct orchestration, closed two-platform metadata, and the focused support module are justified. R5's import-direction check found no cycle or layering violation. Routine length alone is not scored because the code largely uses named operations and linear guards.

Balanced score: 100 − 5 for each of three warnings = 85. Fixes are intentionally deferred to the implementation stage.
