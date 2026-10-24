# Brooks-Lint Health Dashboard

- [Brooks-Lint Health Dashboard](#brooks-lint-health-dashboard)
  - [Dashboard](#dashboard)
  - [Module Dependency Graph](#module-dependency-graph)
  - [Test Suite Map](#test-suite-map)
  - [Top Findings](#top-findings)
    - [Warning](#warning)
  - [Verification and accepted tradeoffs](#verification-and-accepted-tradeoffs)
  - [Recommendation](#recommendation)

**Mode:** Health Dashboard

**Scope:** All 26 changed paths on `3-update-build-and-publish` at `57a1103`, relative to base branch `main` at merge-base `0f4585ffd95c5bad1896b4bcd5369e2a1985dc1a`. The branch has one implementation commit. Local `main`, not the older `origin/main`, is the branch's verified base. Deleted legacy tooling/tests, new release tooling/tests, build/development configuration, version metadata, documentation, and implementation evidence were included.

**Composite Score:** 98/100

**Trend:** 96 → 98 (+2). The previous Health Dashboard reviewed the plan, not implemented code; this is not a like-for-like improvement measurement.

Request changes before merging: committed-source identity has a reproducible gap, and a Docker fixture asserts connection behavior contradicted by the real CLI. The score is a capped maintainability dashboard, not publication authorization or a release-safety certificate.

## Dashboard

- Code Quality: 100/100. No separate R1/R2 finding. The Bash sequence is linear, named guards isolate decisions, and build-argument ownership moved out of duplicated Compose settings.
- Architecture: 95/100. W1: index cleanliness substitutes for proving that executed settings/scripts belong to the captured commit.
- Tech Debt: 100/100. No additional R1–R6 finding in this abbreviated scan. A single supported engine, fixed upstream baseline, and deliberately narrow builder support are coherent choices rather than speculative infrastructure.
- Test Quality: 95/100. W2: the Docker fake implements an incorrect default-context rule and does not model explicit builder arguments.
- Scoring uses balanced deductions, with each warning assigned to one dimension only: `100 × 0.25 + 95 × 0.30 + 100 × 0.25 + 95 × 0.20 = 97.5`, rounded half-up to 98. No `.brooks-lint.yaml` was found. Two warnings; no Critical or Suggestion findings.

## Module Dependency Graph

```mermaid
graph TD
  Operator[Operator] --> Shell[release.sh: publication sequence]
  Shell --> Guards[release-common.sh: publication guards]
  Shell --> Data[release-data.py: bounded adapters and identity]
  Guards --> Data
  Data --> Worktree[Working-tree settings, VERSION, scripts]
  Data --> Git[Git status, committed blobs, refs, archive]
  Data --> Docker[Docker CLI and selected Buildx]
  Data --> HTTPS[Gitea and OCI evidence via curl]
  Shell --> Docker
  Docker --> Builder[Verified native Docker builder]
  Builder --> Snapshot[Committed Dockerfile snapshot]
  Builder --> Registry[OCI staging and latest]
  Compose[Compose deployment and local builds] --> Defaults[Dockerfile Baikal defaults]
  Snapshot --> Defaults
  Fixtures[Disposable tests and command ports] --> Shell
  NativeTests[Real CLI and HTTPS checks] --> Data
```

No module cycle was found. Shell policy over Python I/O helpers is an intentional adapter boundary, and composition-root fan-out is not itself disorder. W1 concerns the missing invariant between working-tree inputs and committed blobs, not an argument for adding a framework or rich domain hierarchy.

## Test Suite Map

- 30 local/interface/data/policy tests: six `BashInterfaceTests`, 17 `BashDataTests`, and seven `RegistrySecurityTests`.
- 58 command-integration tests: 56 `BashPublicationTests` using disposable Git and fake command ports, plus two daemon-free real CLI plugin-discovery tests.
- Four real curl HTTPS integration tests against disposable local certificates/endpoints.
- Total: 92 automated tests. No live production-publication E2E tests. The implementation report separately records manual AMD64/ARM64 build and Apache/PHP smoke results; those are not included in the automated count.
- Names and failure-side-effect assertions generally express clear scenarios. Integration-heavy coverage is justified for a release CLI, and the reported full suite remains below ten minutes; no test-pyramid ratio finding is warranted merely from counts.
- Existing tests do not cover Git index flags hiding modified release inputs. The context fake's false semantics can pass independently of native routing behavior, as reproduced in W2.

## Top Findings

### Warning

**W1 — R5 Dependency Disorder: a clean index does not prove committed publication inputs**

- Symptom: `scripts/release-data.py:110-140` reads configuration, version, and script hashes from the working tree, while `source()` at `243-263` relies on `git status --porcelain` to prove cleanliness. It never compares those bytes with the captured commit's blobs. Git's `assume-unchanged` and `skip-worktree` flags can hide modified tracked files from that status check. Snapshot construction at `643-671` still exports committed bytes, leaving executed publication policy/settings and the claimed source snapshot under different authorities.
- Source: *Clean Architecture* — explicit policy/adapter boundaries and invariant ownership; *Code Complete* — defensive programming and validation of the property actually required.
- Consequence: A release can execute uncaptured configuration or scripts, complete all publication stages, and record an identity that a genuinely clean checkout of the advertised source cannot reconstruct. This is not an external attacker demonstration; it is a trusted-operator/index-state failure that violates the promised clean, committed release contract and creates difficult-to-recover verification failures.
- Remedy: Before reading release credentials or granting publication authority, bind every executed release input to the captured commit: configuration, `VERSION`, and the three release scripts must byte-match regular committed blobs, or execute/read them from a validated committed snapshot. Reject unsupported index flags as an additional diagnostic, not as a substitute for byte comparison. Repeat the invariant in source/config guards. Add regressions for hidden changes to configuration and a release script using both index flags, asserting refusal before login/build/tag/promotion/release writes and successful verification from a clean checkout after a valid publication.
- Evidence: In an existing disposable `BashPublicationTests` fixture, marked `scripts/release.json` with `git update-index --assume-unchanged`, changed only its `username` without committing, and confirmed `git status --porcelain --untracked-files=all` returned empty. The normal fixture release returned zero and emitted `build`, `tag-push`, `promote`, and `release-post`; its config hash differed from the committed blob. Restoring the committed file and clearing the flag left a clean checkout, but completed verification returned one with `Release stopped: Conflicting publication identity`. All effects stayed inside disposable fixtures.

**W2 — T4 Mock Abuse: Docker connection and builder selection are asserted against an inaccurate fake**

- Symptom: `tests/fixtures/bash_release_ports.py:41-64` selects the Unix socket whenever `DOCKER_CONTEXT=default` is explicitly set, ignoring `DOCKER_HOST`. `tests/test_bash_release.py:372-376` then asserts that rule as preserved behavior. The same fake derives builder identity only from environment/current state, ignoring the positional builder passed to `inspect` and `--builder` passed to build/imagetools. Its event assertions cannot establish that explicit pinning actually wins over another selection source.
- Source: *The Art of Unit Testing* — mock completeness and realistic dependency contracts; *xUnit Test Patterns* — test doubles must preserve the behavior relevant to the assertion.
- Consequence: Passing connection-preservation tests can validate the fake's invented local routing rather than Docker's actual effective endpoint, and dropping/misrouting explicit builder arguments can remain invisible. This weakens the evidence around the very credential/transport boundary the plan required. It does not establish a current production routing error: the real `connection()` helper returned the actual TCP endpoint in the native probe.
- Remedy: Correct the fake's default-context semantics and parse the builder selectors used by the production commands. Add daemon-free native context conformance cases with explicit default plus `DOCKER_HOST`, including temporary TLS material, and compare captured endpoints before/after isolation. Add a selector-conflict test that can pass only when explicit builder arguments are honored, or a targeted mutation check showing that removing the explicit pin is detected. Keep plugin-discovery evidence separate from endpoint/builder-routing evidence.
- Evidence: The existing `test_explicit_default_context_keeps_precedence_over_host` passed. With real Docker CLI 29.9.2, `DOCKER_CONTEXT=default` and `DOCKER_HOST=unix:///tmp/opencode/review-no-daemon.sock`, native `docker context inspect default` reported that nonexistent socket, and server-info lookup attempted that socket rather than the normal daemon. With disposable valid CA/client material, explicit default plus `DOCKER_HOST=tcp://127.0.0.1:9` reported the TCP endpoint and TLS material; `connection()` also returned that TCP endpoint. No token, login, production service, or actual remote daemon was used.

## Verification and accepted tradeoffs

- Re-ran 36 interface/data/security/native-plugin/real-HTTPS tests; all passed in 3.861 seconds. Re-ran the explicit-default fake connection test separately; it passed, illustrating W2 rather than disproving it. Two disposable publication reproductions confirmed W1, including failure after restoring committed inputs.
- `git diff main...HEAD --check` passed. The implementation report's earlier full 92-test pass and both-architecture build/runtime results remain prior evidence; the full five-minute suite and image builds were not repeated during this review.
- The native context probe initially lacked temporary TLS files and could not inspect a usable TLS context. Repeating it with generated disposable certificates succeeded; the W2 finding uses the successful native metadata result, not that setup failure.
- The confirmed-promotion state, non-force tag identity, bounded inventories, ambiguous-startup refusals, private credential handling, and legacy safeguard migration are substantial improvements. This scan found no new reason to undo them.
- Refusing `docker-container`/remote/Kubernetes drivers with unprovable effective trust is an explicit documented fail-closed decision, not an implementation omission requiring an insecure bypass. Lack of native negative daemon-TLS or live publication tests is disclosed, not presented as passing evidence.
- The old deployment pin, application defaults/checksum, persistent paths, health check, and network port remain unchanged. Retired archives/re-release/package-association behavior is intentionally removed and its compatibility impact is documented.
- No implementation, plan, token, persistent data, application deployment, or production remote state was modified in this review. Only this report and dashboard history are committed.

## Recommendation

Close W1 before merging or authorizing a live release, then correct W2 so connection-preservation claims refer to native behavior rather than fixture assumptions. Keep the remedies narrow: committed-input validation and adapter-conformance tests, not another release framework. Architecture has the highest operational leverage here; a focused follow-up on source/identity boundaries is more useful than a whole-project refactor. Re-run the affected negative-side-effect and clean-checkout verification cases after fixes, then the full suite. The numerical score does not override these requested changes.
