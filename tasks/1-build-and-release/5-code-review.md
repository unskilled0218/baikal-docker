# Brooks-Lint Review

**Mode:** PR Review
**Scope:** All branch changes on `1-build-and-release` versus base branch `main`, from merge base `7e70f4df7e573c309978ca8f009d9e5635b1a58d` through `c21ce31580a40c1482ec0078a94a593518e56d19`: 5 commits, 9 files, 962 additions, and 80 deletions. Risk-focused sampling prioritizes repository identity, source capture, credentials, TLS, image identity, failure handling, and the integration fixture.
**Health Score:** 80/100
**Trend:** 85 → 80 (−5) over the last 2 PR Review runs. The previous score describes the pre-revision plan, so this is a scope change rather than a like-for-like implementation regression.

The normal release path is verified, but chained Git URL rewrites can bypass the repository identity check, and discarded tool diagnostics make release failures unnecessarily difficult to resolve.

## Reviewed changes

- `.gitignore`: Python cache exclusion.
- `README.md`: quick start and documentation links.
- `VERSION`: independent Docker-project version.
- `docs/operations.md`: operational documentation moved from README.
- `docs/release.md`: requirements, origin-based connection, CA trust, token-file invocation, publication, recovery, and verification.
- `scripts/release.sh`: Bash entry point and tracing control.
- `scripts/release.py`: preflight, HTTPS helper, committed snapshot build, tag publication, Forgejo release, and cleanup.
- `tasks/1-build-and-release/4-implemented.md`: implementation and follow-up records.
- `tests/test_release.py`: disposable Git/TLS fixtures, Docker fake, and behavior checks.

Reviewed all five implementation/follow-up commits, not only the final documentation split. The original goal, plan, and plan review provide context; later user instructions supersede the separate Forgejo URL/repository inputs and interactive token prompt. No `.brooks-lint.yaml` exists; all risks are enabled with balanced scoring. No generated files were excluded.

## Findings

### Critical

**R6: Domain Model Distortion — A verified Git URL can be rewritten again before publication**

Location: `scripts/release.py:145–160` and `scripts/release.py:195–197`; related fixture boundary at `tests/test_release.py:146–154` and single-rewrite test at `tests/test_release.py:381–385`.

Symptom: Preflight captures `git remote get-url --push --all origin`, compares that string with the API-advertised clone URL, and then supplies the captured string to `git ls-remote` and `git push`. Those commands perform their own Git URL rewriting. A `pushInsteadOf` rule that resolves the original alias to URL A, combined with an `insteadOf` rule matching A, makes the later commands operate on destination B even though the Forgejo identity check verifies A.

Source: Domain-Driven Design — Entity identity and invariant ownership; Code Complete — defensive programming and explicit invariant validation. The tag push and release API must identify the same repository throughout publication, rather than merely share an intermediate URL string.

Consequence: Tag conflict lookup and the actual push can target a different repository from the authenticated Forgejo API. The script can publish the built commit to B before creating or attempting to create a release in A, violating the core same-repository invariant. A later API/tag check cannot undo the earlier push to the wrong destination.

Evidence: A review-only probe created a disposable source repository and bare remote. `url.https://forgejo.invalid/dev/repo.git.pushInsteadOf=alias:repo` made `get-url --push` return `https://forgejo.invalid/dev/repo.git`. A second `url.<disposable-bare-path>.insteadOf=https://forgejo.invalid/dev/repo.git` caused the exact explicit push form used by the script, including `--no-follow-tags --no-force`, to publish the annotated tag to that local bare path. No network connection to `forgejo.invalid` was needed. The existing fixture rewrites its expected URL to the local path before real Git executes the network operation, so its single-rewrite test cannot detect this second resolution.

Remedy: Before tag lookup or building, prove that using the captured URL as a new Git argument resolves to the same verified destination, and reject further-changing rewrite chains. Alternatively, freeze or isolate URL-rewriting configuration for the lookup and push subprocesses while preserving necessary transport and authentication settings. Add a disposable two-destination regression scenario that exercises real Git rewriting at both resolution points and asserts that no tag reaches the unverified destination.

### Warning

**R1: Cognitive Overload — All failing child commands discard their actionable diagnostics**

Location: `scripts/release.py:30–35`, `scripts/release.py:109–113`, and `scripts/release.py:250–251`.

Symptom: `run()` captures stdout and stderr but discards both on failure, reporting only the executable and exit code. Curl failures are reduced further to a generic transport/TLS message. Thus missing Git identity, authentication rejection, a rejected push hook, a Compose configuration error, a checksum failure, and a missing PHP extension lose the tool's explanation, even though the stage is reported correctly.

Source: Code Complete — defensive programming and error-handling discipline; A Philosophy of Software Design — deep modules should hide mechanics while retaining information callers need to understand failures.

Consequence: Users must reconstruct and rerun internal commands to distinguish causes and resolve a failed release. This is particularly costly after partial publication, where rerunning the whole workflow is rejected by existing-tag checks and the original failure evidence is already gone.

Evidence: Calling the changed `run()` helper with `git rev-parse --verify review-missing-reference` produced only `git command failed (exit 128).`, omitting Git's missing-reference explanation. The same branch handles all build, inspection, alias, tag, and push errors. The build operation contains several independent checks that can share the same nonzero exit code.

Remedy: Preserve the executable's subcommand and a safe diagnostic category in the public error. Retain sensitive or potentially untrusted output in restricted diagnostic files, or expose bounded, sanitized excerpts after excluding the token, authentication headers, and arbitrary API bodies. Preserve curl's exit code so certificate validation, DNS resolution, connection, and timeout failures can be distinguished. Add failure assertions for useful diagnostic information as well as the completed publication stage.

## Quick Test Check

Changed production behavior has corresponding tests, including real TLS validation, actual Git tag state, snapshot source, publication ordering, credentials, failure stages, and image identity. The Docker fake and Git transport shim are justified seams for local tests and still support behavior assertions; their size alone is not mock abuse. Test names and unittest failure locations provide clear scenario context, so assertion-count or fixture-length thresholds do not justify additional findings.

The chained-rewrite blind spot is included in the Critical finding rather than counted again as a separate test warning. The integration-heavy suite is appropriate for this command-line orchestration and completes in roughly 37 seconds. R2, R3, R4, and R5 produced no additional supported findings; linear guard clauses and direct standard-library orchestration are reasonable here.

## Verification

- `bash -n scripts/release.sh`: passed during this review.
- `python3 -m unittest discover -s tests`: passed during this review, 30 tests.
- `git diff --check`: passed before adding this review report.
- Review-only probes used disposable local Git repositories and the current helper implementation. They confirmed second-pass URL rewriting and loss of command diagnostics. An interruption probe did not reproduce delayed shutdown; no interruption finding is reported.
- Earlier in this task session, after Compose installation, `docker compose build baikal`, the authenticated Forgejo preflight, and the script's real committed-snapshot build passed. The user-authorized `v0.1.0` release succeeded at `https://git.lan/dev/baikal-docker/releases/tag/v0.1.0` for commit `c21ce31580a40c1482ec0078a94a593518e56d19`. These are prior verification results, not new publications made during the review.
- No implementation fixes, new production releases, or changes to existing tags were made in this review stage.

## Summary

Address the repeated Git URL-resolution boundary first, then retain useful failure diagnostics without exposing credentials. The branch exceeds 500 changed lines, which raises review and change-propagation cost, but its nine files belong to one release workflow and its documentation/tests; size alone does not establish tangled responsibilities or warrant another scored finding.

Balanced score: 100 − 15 for one Critical − 5 for one Warning = 80. The successful real release and passing fixture suite establish the ordinary path, while the disposable rewrite probe shows why they do not establish the invariant for all supported Git configurations.
