# Brooks-Lint Health Dashboard

- [Brooks-Lint Health Dashboard](#brooks-lint-health-dashboard)
  - [Dashboard](#dashboard)
  - [Module Dependency Graph](#module-dependency-graph)
  - [Test Suite Map](#test-suite-map)
  - [Top Findings](#top-findings)
  - [Verification and limitations](#verification-and-limitations)
  - [Recommendation](#recommendation)

**Mode:** Health Dashboard

**Scope:** Plan-only design review of `tasks/6-link-package-by-default/2-plan.md` at `a3777b4`, against its goal, current release orchestration/data helpers, related tests/documentation, and task 5's recorded API evidence. This is not a whole-project health assessment or an implementation review.

**Composite Score:** 100/100

**Trend:** Stable at 100. The previous dashboard covered task 5's one-time operation plan, so equal scores do not establish equivalent implementation maturity or whole-project health.

No actionable plan defect was found. The proposed default has explicit authorization boundaries, lifecycle placement, content verification, and failure coverage; implementation and compatibility remain to be verified.

## Dashboard

- Code Quality: 100/100. The proposed plan change separates inspection, guarded linking, and orchestration. Changes to the three existing scripts, fixtures, and release docs serve one publication capability, not unrelated change propagation. No R1/R2 finding.
- Architecture: 100/100. Package protocol details remain in the data/HTTP layer; Bash owns phase ordering and mutation guards. Existing transport, credentials, source checks, and configuration remain authoritative. No new dependency cycle or R5 finding is proposed.
- Tech Debt: 100/100. No new R1–R6 finding. Identity is configuration-derived, package and repository basenames are distinct, and the new capability does not require a second transport framework, recovery engine, or configuration switch. The state records fit this transaction-style domain without a richer object model.
- Test Quality: 100/100. The plan covers negative effects and final state, not just successful POST calls. Fast helper tests carry malformed-input matrices; CLI cases verify sequencing; a local HTTPS case verifies real empty-body transport. No planned T1/T2 defect was found.
- Balanced scoring, zero Critical/Warning/Suggestion findings: `100 × 0.25 + 100 × 0.30 + 100 × 0.25 + 100 × 0.20 = 100`. The code-quality dimension evaluates the proposed plan change. No `.brooks-lint.yaml` was found. Scores describe the plan only, not unimplemented code or live publication readiness.

## Module Dependency Graph

```mermaid
graph TD
  Shell[release.sh: fresh and completed paths] --> Guards[release-common.sh: mutation guards and success]
  Shell --> Data[release-data.py: narrow helper actions]
  Guards --> Data
  Data --> Config[Validated run-owned settings and captured target identity]
  Data --> Package[Package inspection, classification, and ensure logic]
  Package --> HTTP[Existing bounded HTTPS and JSON helpers]
  HTTP --> Capture[Existing bounded process and stream capture]
  HTTP --> Credentials[Existing private run-owned authentication files]
  Package --> API[Configured repository and package API routes]
  Unit[Planned focused helper tests] --> Package
  CLI[Disposable publication command ports] --> Shell
  TLS[Real local HTTPS test] --> HTTP
```

The graph describes proposed responsibilities, not new files already present. Production code must not depend on test fixtures. The generic HTTPS helper does not itself allowlist the configured host; fixed-origin URL construction remains the package layer's responsibility, as required by the plan.

## Test Suite Map

- Existing baseline from the preceding implementation record: 113 tests, comprising 32 interface/local-policy/selector cases, 70 release-fixture cases, seven native CLI discovery/context cases, and four local HTTPS cases. These are structural categories rather than a strict unit/integration ratio, and they were not rerun in this review.
- Planned unit/helper coverage: `tests/test_package_association.py`, with HTTP/time seams but real identity validation, pagination, classification, content comparison, and outcome reconciliation. Exact future test counts cannot be determined before implementation.
- Planned CLI integration coverage: existing disposable Git/registry/Docker ports extended with package state. Cases distinguish absent-before-build from absent-at-ensure, correct-link no-op, foreign preflight refusal, verified staging reuse, completed metadata-only linking, and later drift. Adding `package-link` to shared no-write assertions prevents old regressions from silently permitting a new mutation.
- Planned transport coverage: one real local-HTTPS empty POST success case, retaining trust and redirect tests. Emitting zero bytes rather than JSON `null` in the fake is explicitly required, reducing fixture/protocol mismatch.
- Production end-to-end coverage: none authorized by this task. The live task-5 operation is historical endpoint evidence, not an end-to-end test of the new publisher. API association and Packages UI evidence remain distinct.
- The earlier full-suite feedback warning remains unresolved and outside this plan's remediation scope. The plan acknowledges its fifteen-minute baseline, prioritizes fast focused checks, and retains the full regression gate without claiming a performance improvement.

## Top Findings

None. The plan addresses the significant design risks before selecting the default-linking remedy:

- Explicit-null association is the only write-authorizing state; missing fields, denied reads, foreign identity, incomplete inventory, and inconsistent versions fail closed (`2-plan.md:27-32`). This follows the defensive-programming discipline in *Code Complete* without inventing absence from failed reads.
- The first normal staging push may create a package, but linking itself must wait for verified content and precede Git tag/promotion/release writes (`2-plan.md:44-46`). Content preservation is measured across the link, not across intentional publication changes.
- The completed-path metadata exception is explicit and follows all existing ownership/content checks; it does not adopt old script/config identities or repair partial releases (`2-plan.md:47-48,79,90`). This treats observable recovery behavior as a contract, consistent with *Software Engineering at Google*, rather than changing it accidentally.
- One POST, fresh content-aware verification, transport-only reconciliation, bounded reads, and no rollback constrain uncertain outcomes (`2-plan.md:36-40`). Configured ownership and package-wide mutation remain distinct from registry login identity.
- A focused test layer plus a smaller sequencing/transport layer reflects change risk and feedback cost, consistent with *How Google Tests Software* (`2-plan.md:53-58,70`). Existing integration coverage is retained, not dismissed solely because it is integration-heavy.

## Verification and limitations

- Read all 92 plan lines and the latest goal. Inspected current `settings()`, `http()`, fresh/completed branches, `scan()`/`fresh_guard()`/`attempt()`, retry documentation, representative replay/partial-state tests, real HTTPS test seam, and task 5's recorded association result.
- Existing settings allow different image/repository basenames while restricting the image host/owner. The plan correctly derives each route component separately rather than copying the historical hardcoded link route.
- Existing `http()` returns raw empty bodies and accepts `201`; it rejects unsupported statuses such as `403`. The plan's fail-closed status handling and bodyless POST do not require weakening that contract. The planned local HTTPS addition checks this behavior beyond a mocked response.
- Existing completed verification is read-only and skips staging. The plan intentionally changes only the fully verified unassociated case, requires documentation/tests for that exception, and retains invalid-completed and partial-startup refusals. Historical releases with old script hashes remain outside the new ownership proof.
- There is still no conditional server-side link or atomic cross-service snapshot. External writer serialization, immediate rechecks, and refusal on drift are accepted operational prerequisites, not concurrency guarantees. Bounded inventories also deliberately refuse sufficiently large packages rather than trusting a truncated view.
- No implementation, test execution, real credential access, network request, live package operation, version update, or plan revision occurred during this review. Future unit/integration success must not be relabeled as native daemon trust, broad server-version compatibility, or successful live publication.

## Recommendation

Proceed to implementation within the plan's scope. Preserve the explicit phase distinctions and test their ordering: foreign preflight refusal, first-push package creation, link-before-tag behavior, correct-link zero-write replay, and the fully validated completed metadata exception. No plan revision or additional framework is recommended. Record actual suite results and remaining live/concurrency limitations before claiming the default is implemented.
