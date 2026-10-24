# Brooks-Lint Health Dashboard

- [Brooks-Lint Health Dashboard](#brooks-lint-health-dashboard)
  - [Dashboard](#dashboard)
  - [Module Dependency Graph](#module-dependency-graph)
  - [Test Suite Map](#test-suite-map)
  - [Top Findings](#top-findings)
    - [Warning](#warning)
  - [Recommendation](#recommendation)

**Mode:** Health Dashboard

**Scope:** Design review of `tasks/3-update-build-and-publish/2-plan.md` at `f6d72c1`, checked against current release code/tests and reference commit `1d051b36888fd64d9bfcd49e8e09f504943b6a1a`. Scores assess the proposed plan, not implemented behavior or production readiness.

**Composite Score:** 96/100

**Trend:** First Health Dashboard run; existing history contains only PR Review records.

Revise two preflight requirements before implementation; the migration boundaries and publication-state safeguards are otherwise well defined.

## Dashboard

- Code Quality: not scored because no implementation diff exists. Reviewed the proposed change surface for cognitive load and change propagation; no separate finding.
- Architecture: 90/100. Two warnings concern Docker transport authority and plugin-selection preservation.
- Tech Debt: 100/100. No additional finding; one release engine, a fixed upstream baseline, and Dockerfile-owned application defaults limit duplicated decisions.
- Test Quality: 100/100. No separate finding in the planned coverage; real-tool limitations and legacy behavior mapping are acknowledged. This does not certify tests that have not been written.
- Calculation: balanced deductions of five points per warning; `(90 × 0.30 + 100 × 0.25 + 100 × 0.20) / 0.75 = 96`. PR weight is redistributed because no implementation diff exists. Findings are counted once, even when their remedies include tests. No `.brooks-lint.yaml` was found.

## Module Dependency Graph

Proposed dependencies, not a verified implemented graph:

```mermaid
graph TD
  Operator[Operator] --> Shell[release.sh: publication policy]
  Shell --> Common[release-common.sh: guards]
  Shell --> Data[release-data.py: bounded data and I/O]
  Common --> Data
  Data --> Settings[release.json, VERSION, committed notes]
  Data --> Git[Git source and annotated tags]
  Data --> HTTPS[Gitea and OCI HTTPS evidence]
  Shell --> Docker[Docker CLI and selected Buildx plugin]
  Docker --> Builder[Selected BuildKit builder]
  Builder --> Registry[OCI registry writes]
  Builder --> Snapshot[Committed Dockerfile snapshot]
  Compose[Compose: local build and deployment] --> Defaults[Dockerfile Baikal defaults]
  Snapshot --> Defaults
```

No planned dependency cycle is evident. Bash policy and Python boundary helpers are appropriate for this workflow; a transaction script does not require a rich domain-object hierarchy. The important unresolved boundary is that HTTPS evidence reads and Docker/BuildKit publication do not necessarily share transport configuration.

## Test Suite Map

- Existing `tests/test_release.py` contains 65 statically declared test methods: 52 release orchestration checks, five archive-contract checks, four registry-TLS checks, and four destination/security checks. Dynamically attached failure tests are additional; these are structural counts, not executed results.
- Existing pure/local checks include destination normalization, registry-security policy, and archive validation. Integration checks combine disposable Git/HTTPS fixtures, fake Docker orchestration, and real client TLS behavior. No production publication or real application-runtime E2E coverage is established by these fixtures.
- Planned replacement uses the pinned reference's Bash release tests and fake command ports, with Baïkal snapshot/configuration checks, partial-publication scenarios, real plugin discovery where available, and optional image/runtime smoke checks. Future unit/integration/E2E counts cannot be determined from the plan.
- N1 has a clear state invariant and negative side-effect assertions. N2 also has relevant scenarios, but its selection mechanism and verification gate remain unresolved in W2. Avoid deleting existing transport-security tests until W1's explicit migration decisions are recorded.
- Tests were not run because this review changes only review documentation and score history.

## Top Findings

### Warning

**W1 — R5 Dependency Disorder: HTTPS reads do not establish secure publication transport**

- Symptom: `2-plan.md:26,42,45,50,55` removes the old engine and promises enabled HTTPS plus migration of relevant TLS checks, but does not explicitly preserve its insecure-registry refusals. Current `scripts/release.py:109-128` rejects insecure target entries, insecure CIDRs, missing daemon security metadata, and unverifiable remote-daemon DNS; `tests/test_release.py:1169-1180` protects those cases. The pinned reference helper verifies curl HTTPS but does not implement equivalent daemon checks. Direct Buildx publication additionally moves the push into the selected BuildKit builder's transport boundary.
- Source: *Clean Architecture* — Dependency Inversion and explicit infrastructure boundaries; *Code Complete* — defensive programming and explicit failure paths.
- Consequence: A mechanical adoption can validate registry evidence over HTTPS while allowing login/build/push through a differently configured insecure daemon or builder. Removing the old tests as engine-specific could silently erase an existing credential and publication safety contract.
- Remedy: Add an explicit transport-preflight decision covering Docker login and the selected builder's registry access. Preserve existing insecure-target/CIDR and unverifiable-evidence refusals where applicable, and define supported builder drivers and how their effective trust configuration is established. Refuse unsupported or unprovable configurations before credential-bearing Docker operations or publication writes; do not assume daemon metadata alone proves BuildKit trust. Require negative tests for explicitly insecure targets, insecure CIDRs, unavailable security evidence, and builder/daemon trust mismatches. Separate simulated policy evidence from any unavailable native TLS checks in the implementation report.

**W2 — R5 Dependency Disorder: Buildx preservation lacks an executable selection contract**

- Symptom: `2-plan.md:44,54,70,79` requires preserving the originally selected plugin, but does not specify how to discover its resolved path, how private Docker configuration will expose it, or what identity evidence prevents fallback. Native discovery tests remain optional even though preserving native discovery is an acceptance criterion. The pinned reference's `auth()` creates a private config containing only `auths`; its release shell then changes `DOCKER_CONFIG`, which is the known failure boundary.
- Source: *A Philosophy of Software Design* — Information Hiding and interface complexity; *Clean Architecture* — Stable Dependencies and explicit adapter contracts; *How Google Tests Software* — change coverage at the real failure boundary.
- Consequence: Implementation may preserve a version string or discoverable directory without preserving the executable Docker actually chooses. Fake-port tests can pass while a config-local plugin disappears or a competing system plugin takes over during credential-bearing operations.
- Remedy: Make a bounded native-discovery feasibility check the first N2 implementation step. Specify the supported Docker CLI versions, the exact evidence used to select an absolute plugin path, the private discovery mechanism, and the identity check repeated after isolation. A concrete candidate is to expose only the captured plugin through a private `cli-plugins/docker-buildx` entry and verify the resolved selection; do not copy an entire unreviewed plugin/auth directory. Require a daemon-free real Docker CLI regression with a config-local plugin and a competing system candidate before marking N2 verified. If that tool is unavailable, report N2 as unverified and block publication-readiness claims rather than treating fake-port success as closure. Do not introduce a general plugin-management subsystem.

## Recommendation

Update `2-plan.md` to resolve W1 and W2 before implementation. Keep its narrow N1 transition, explicit deployment pin, immutable digest usage, bounded inventories, and refusal of ambiguous retry states. The architectural boundary needs the most attention; a focused review of Docker/BuildKit preflight and credential isolation is more valuable than expanding the migration into a whole-project refactor. This review does not change the plan, implementation, secrets, deployment, or remote publication state.
