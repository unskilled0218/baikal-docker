# Brooks-Lint Health Dashboard

- [Brooks-Lint Health Dashboard](#brooks-lint-health-dashboard)
  - [Dashboard](#dashboard)
  - [Module Dependency Graph](#module-dependency-graph)
  - [Test Suite Map](#test-suite-map)
  - [Top Findings](#top-findings)
  - [Review assessment](#review-assessment)
  - [Recommendation](#recommendation)

**Mode:** Health Dashboard

**Scope:** Plan-only review of `tasks/4-fix-release-review-warnings/2-plan.md` at `28fd87a`, checked against its goal, the previous branch review, current release entry points, committed-input handling, and Docker test adapters. This is not a new review of all changes on the parent task's branch.

**Composite Score:** 100/100

**Trend:** 98 → 100 (+2). The prior record reviewed implemented branch changes; this record assesses a remediation plan. The difference does not establish an implementation improvement.

The plan is ready for implementation. No new actionable plan findings were identified; the existing code warnings remain open until the fixes and required verification are complete.

## Dashboard

- Code Quality: not scored because this scope contains no implementation diff. The proposed changes are limited to committed-input validation, adapter correctness, supporting tests, and relevant version/documentation updates.
- Architecture: 100/100. One shared validation boundary owns the source-identity invariant; local validation remains independent of Git, credentials, and remote services.
- Tech Debt: 100/100. No additional R1–R6 finding. The plan avoids duplicate protected-file policies, a second release engine, generic plugin infrastructure, and unrelated application changes.
- Test Quality: 100/100. No additional test-plan finding. Hidden-input cases, independent blob comparison, second-checkout verification, native context observations, and selector-conflict/mutation checks address the diagnosed failure modes.
- Balanced scoring with no findings: `(100 × 0.30 + 100 × 0.25 + 100 × 0.20) / 0.75 = 100`. PR weight is redistributed because the reviewed scope is plan-only. No `.brooks-lint.yaml` was found. This score describes the plan, not unimplemented behavior or publication readiness.

## Module Dependency Graph

Proposed responsibility boundaries, not a verified future implementation:

```mermaid
graph TD
  Validate[--validate] --> Local[Local settings parser]
  Publish[Publication sequence and guards] --> Binding[Shared committed-input validation]
  Binding --> Git[Captured commit and bounded regular blobs]
  Binding --> Worktree[Protected worktree bytes and index diagnostics]
  Binding --> Checked[Compared bytes for parsing and identity hashes]
  Publish --> Trust[Existing Docker plugin and transport checks]
  Publish --> Effects[Existing guarded publication operations]
  Native[Daemon-free native context tests] --> Connection[Real Docker connection adapter]
  Fake[Corrected command-port fixture] --> Selectors[Endpoint and explicit builder selection]
  Regression[Hidden-input and selector-conflict regressions] --> Publish
```

The graph has no proposed cycle. Keeping policy in one validation boundary follows *Clean Architecture*'s invariant ownership and *The Pragmatic Programmer*'s DRY principle without adding a framework. Native observations constrain the fake's contract instead of making production routing conform to invented test behavior.

## Test Suite Map

- Current baseline: 92 automated tests comprising 30 local/interface/data/policy checks, 58 command-integration checks including two native plugin-discovery tests, and four real HTTPS checks. This is existing structural context, not a test run performed for this review.
- Planned additions protect each publication input under both Git index flags, byte comparison independently of flag refusal, unsafe/missing/oversized blobs, later-phase changes, and successful verification from another clean checkout.
- Planned Docker coverage combines direct selector-precedence cases, corrected explicit-default behavior, native Unix/TCP context metadata before/after isolation, and tests sensitive to missing builder pins. Disposable committed mutations avoid accidental success caused solely by the new dirty-source guard.
- Final test counts cannot be derived from the plan because implementation may group cases parametrically. No live publication E2E tests or application rebuilds are required for this tooling-only correction. Missing native tools leave the relevant gate unverified, even if fake tests pass.

## Top Findings

No new Critical, Warning, or Suggestion findings in the plan. The previous branch's W1 and W2 are not closed by this document; they are the explicit implementation targets.

## Review assessment

- W1 is addressed at its actual boundary: `2-plan.md:25-30` requires captured-commit blob equality, hashes/parsing from the same compared bytes, bounded regular-file reads, explicit index-flag refusal, and repeated checks before mutations. Index cleanliness or flag diagnostics alone cannot satisfy acceptance. `--validate` retains its distinct file-only contract.
- The source-proof tests at `2-plan.md:35-39` include both negative side-effect assertions and the missing positive reconstruction check. Using semantically valid hidden edits avoids tests that pass only because settings syntax or a notes heading is invalid.
- W2 is addressed without inventing a production routing defect: `2-plan.md:43-54` corrects the fake's default-plus-host rule, preserves named-context behavior, models explicit selectors, and requires native metadata conformance plus omission-sensitive pin tests. Plugin discovery, endpoint selection, and daemon TLS evidence remain separate.
- The plan explicitly limits self-validation to trusted-operator/index mistakes. It does not promise protection against a deliberately malicious launcher, atomic filesystem snapshots, cross-service rollback, or independent builder configurations whose loaded trust cannot be proven. These are justified scope limits, not omitted implementation requirements.
- The patch version, concise README update, retained historical notes, unchanged deployment/application settings, stable final-suite requirement, and no-production-publication rule keep delivery bounded. No extra plan revision is needed on the evidence reviewed.
- No runtime tests were run for this plan review. Implementation code, the plan itself, credentials, persistent data, and remote services were not modified. Only this report and dashboard history are committed.

## Recommendation

Proceed with the planned implementation. Verify source binding first, then correct and validate Docker adapter semantics, and only mark W1/W2 closed after the specified negative-side-effect, clean-checkout, native-conformance, and full-suite checks pass. Review the implemented boundaries and evidence again before merge; neither this plan score nor a skipped native gate authorizes live publication.
