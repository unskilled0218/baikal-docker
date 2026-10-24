# Brooks-Lint Health Dashboard

- [Brooks-Lint Health Dashboard](#brooks-lint-health-dashboard)
  - [Dashboard](#dashboard)
  - [Module Dependency Graph](#module-dependency-graph)
  - [Test Suite Map](#test-suite-map)
  - [Top Findings](#top-findings)
    - [Warning](#warning)
  - [Verification](#verification)
  - [Recommendation](#recommendation)

**Mode:** Health Dashboard

**Scope:** All 17 implementation/evidence paths in the working tree on `6-link-package-by-default`, relative to its base branch `5-connect-package-to-repository` at `a957d61`. Reflog confirms creation at that shared commit; comparing against `main` would include task 5's separate association work. The implementation is still uncommitted while its full regression suite runs. This review includes its three new untracked files, not just the tracked diff. No review fixes were applied.

**Composite Score:** 99/100

**Trend:** 100 → 99 (−1). The prior dashboard reviewed the plan, not this implementation; this is not a like-for-like regression measurement.

No new runtime blocker was found in this scan. One test-portability warning needs attention, and full-suite verification remains pending; this report is not an unconditional merge sign-off.

## Dashboard

- Code Quality: 100/100. No separate R1/R2 finding. Source/config checks precede the new mutation, configuration derives package/repository identities separately, and changes stay in the existing release boundary rather than introducing another publisher.
- Architecture: 100/100. No R5 finding. Bash owns lifecycle placement; `PackageInspection` owns bounded read evidence and identity validation; `ensure_package()` owns the narrow link transaction. Production code does not depend on fixture modules.
- Tech Debt: 100/100. No additional R1–R6 finding. Explicit state modes account for first-push creation and the completed-path metadata exception. The added private result/target records serve current identity and no-relink requirements rather than speculative recovery features.
- Test Quality: 95/100. W1: the new focused class assumes a harness-specific external temporary directory exists. Otherwise the HTTP seam, real source proof, negative side-effect assertions, CLI sequencing cases, and local empty-POST TLS test provide meaningful differentiated coverage.
- Balanced scoring, counting W1 once: `100 × 0.25 + 100 × 0.30 + 100 × 0.25 + 95 × 0.20 = 99`. One Warning; no Critical or Suggestion findings. No `.brooks-lint.yaml` was found. The pending full-suite result is an explicit verification gate, not a scored code defect or a claimed pass.

## Module Dependency Graph

```mermaid
graph TD
  Shell[release.sh: fresh and completed paths] --> Guards[release-common.sh: scan, mutation guards, success]
  Shell --> Dispatch[release-data.py: package helper actions]
  Guards --> Dispatch
  Dispatch --> Inspect[PackageInspection: identity, pagination, file evidence]
  Dispatch --> Ensure[ensure_package: one guarded link and reconciliation]
  Ensure --> Inspect
  Ensure --> Source[Existing committed source and settings proof]
  Inspect --> HTTP[Existing bounded HTTPS and JSON decoder]
  Ensure --> HTTP
  HTTP --> Capture[Bounded process/stream capture and private auth files]
  Unit[Focused package-policy tests] --> Inspect
  Unit --> Ensure
  CLI[Disposable command-port tests] --> Shell
  TLS[Real local HTTPS tests] --> HTTP
```

These are responsibility edges, including helpers within one Python module, not claims of new packages/imports. The generic HTTP helper requires HTTPS but does not allowlist the configured origin; package routes are constructed under validated captured settings and do not consume server-provided URLs.

## Test Suite Map

- Static AST inventory: 147 methods. There are six interface, 17 data-boundary, seven registry-policy, two selector, and 23 package-policy methods: 55 local/interface/policy cases.
- There are 80 release-fixture methods, seven native CLI discovery/context methods, and five local HTTPS methods. These structural categories are not a strict unit/integration ratio. No production-publication E2E test is authorized or claimed.
- The 23 new policy cases exercise actual JSON parsing, evidence comparison, budgets, target pinning, and committed-source proof behind HTTP/time seams. CLI cases cover mutation ordering and retained effects; the real curl POST case checks empty-body transport rather than pretending a fake establishes server compatibility.
- Shared no-write assertions now include link POST. Correctly linked completed retries still prohibit writes/staging lookup; the separate completed-unassociated case expects exactly the allowed metadata mutation. Old partial-state/content/alias/source tests remain in place.
- The existing long full-suite feedback cost remains a documented limitation, not a newly measured regression. The new 34-case fast gate passed in about five seconds and is documented for iteration; the complete suite remains required. W1 affects use of that fast gate outside the current harness.

## Top Findings

### Warning

**W1 — T1 Test Obscurity: package-policy setup depends on a pre-existing harness directory**

- Symptom: `tests/test_package_association.py:19` unconditionally calls `TemporaryDirectory(..., dir="/tmp/opencode")`. Existing publication/native/HTTPS fixtures choose that directory only if it exists and otherwise use the standard temporary-directory fallback. The new module's class setup therefore fails before any of its 23 methods on an otherwise supported Linux checkout without this OpenCode-specific directory. Neither release verification instructions nor tool prerequisites require operators to provision it.
- Source: *xUnit Test Patterns* — Mystery Guest; *The Art of Unit Testing* — test isolation. A fixture should own its temporary state rather than silently require an unrelated harness directory to be present.
- Consequence: both the documented fast gate and full discovery can fail on ordinary developer/CI environments despite passing here. The current harness masks this external prerequisite, so the new coverage is less portable than the existing suite and can block verification before exercising publisher behavior.
- Remedy: follow the surrounding fixture convention: prefer `/tmp/opencode` when present, otherwise let `tempfile` select its normal temporary directory. Alternatively use one existing shared temporary-root policy if available; do not require privileged directory provisioning or add a new framework for this one choice. Add a controlled missing-preferred-directory setup check. No fix was applied in this stage.
- Evidence: a disposable review probe redirected only this hardcoded directory argument to an absent directory under owned temporary state and invoked the actual class setup. It reproduced `FileNotFoundError` before project initialization. The real `/tmp/opencode` directory and running full-suite fixtures were not changed. This does not claim the current environment lacks the directory; it demonstrates the implicit prerequisite.

## Verification

- Reviewed the 17 changed paths: README/version/settings; three runtime scripts; package association, release, configuration, publication, verification, and new `0.4.0` notes; the implementation record; command ports; publication, package-policy, and HTTPS tests. The reviewed pre-report snapshot SHA-256 is `47e97478cdd501392c7e3f4a741a7fff8fa4a2f19e0edaab07d81c30fc47f891`, computed from sorted path bytes, NUL, file bytes, NUL, including the pending implementation record. Later result bookkeeping may change that record without changing reviewed runtime/test sources.
- The implementation's recorded fast gate passed 34 tests in 5.077 seconds, and ten new publication scenarios passed in 198.627 seconds. The initial policy-only run passed 23 in 1.813 seconds, and initial publication/replay plus HTTPS passed six in 56.869 seconds. These are recorded implementation results, not extra full-suite executions during review.
- Independently reproduced W1 with an isolated setup probe. `git diff --check` passed during review. Earlier Bash syntax, credential-free help/validation, Compose config, version consistency, Python syntax, and Markdown checks are recorded in `4-implemented.md`.
- Full stable-source suite was pending at review commit `b6be854`. It subsequently finished 147 tests in 1385.787 seconds: 146 passed, one failed, no skips. The unchanged existing native TCP/TLS test compared identical filename lists in different orders at `tests/test_docker_boundary.py:223`; an isolated unchanged rerun passed in 0.513 seconds. Log: `/tmp/opencode/task6-full-tests.log`. This is a failed full gate, not an overall pass. The user renewed the merge request after the failure and blocked merge were reported; local commit/archive/merge proceeds with that failed gate documented. No runtime/test fix was applied. The original scoped finding/score is retained; neither the later test failure nor W1 is resolved by merging.
- Static inspection confirms foreign/ambiguous/denied state cannot authorize linking; complete empty evidence is the only pre-build absence authority. The ensure boundary refuses absence, rechecks full content and committed source, sends one empty-body POST, and accepts a lost response only after exact fresh state comparison. Later association checks do not grant a second link.
- The completed metadata exception occurs after existing publication verification; it does not rebuild/recreate a release or adopt older script/config identities. External writer serialization remains required: these read/check/write sequences do not constitute atomic conditional linkage or protect against uncoordinated administrators.
- No real token access, live service request, registry login/build/push, source push, live package mutation, or application deployment was performed during review. The finding probe used only disposable local state. This review changes only its report and dashboard history; implementation remains uncommitted pending its separate verification gate.

## Recommendation

Fix W1 in a subsequent implementation stage and retain the focused negative/sequencing coverage. Record the complete suite's actual result and any missing native checks before committing the pending implementation or merging. No additional runtime merge blocker was found in this abbreviated scan, but neither this score nor historical task-5 endpoint evidence certifies a live `0.4.0` publication. Do not alter the live package or broaden recovery authority to resolve a test-environment issue.
