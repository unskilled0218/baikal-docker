# Brooks-Lint Review

**Mode:** PR Review
**Scope:** `tasks/1-build-and-release/2-plan.md`, checked against `1-goal.md`; design review only.
**Health Score:** 85/100 before revisions, using balanced deductions for three warnings.

The plan covers the requested workflow but leaves three source and publication invariants underspecified; the accompanying revisions address them.

## Findings

### Warning

**R6: Domain Model Distortion — Git and API destinations can identify different repositories**

Symptom: Step 1 selects `origin` and `FORGEJO_REPOSITORY` independently. Step 2 reads the API repository but never verifies that its clone URL matches the Git push destination.

Source: Domain-Driven Design — Entity identity and Aggregate Roots; the tag and release must belong to the same repository identity.

Consequence: An override or changed remote can push the tag to one repository and create a release in another. Forgejo may create the missing tag there, violating the built-commit guarantee.

Remedy: Resolve one effective origin push URL, reject ambiguous multiple push URLs, compare it with the API repository's clone URL after documented normalization, and use that verified destination for both the tag lookup and push. Validate the returned release tag and commit target. Add a mismatch test that fails before the build.

Status: Addressed in plan Steps 1, 2, and 5, acceptance criteria, and decisions.

**R2: Change Propagation — Ambient tool configuration remains an undeclared input**

Symptom: Step 2 specifies verified TLS but does not disable curl's default configuration file. Step 3 asks for a controlled Compose environment without defining file-selection, interpolation, or credential isolation rules.

Source: The Pragmatic Programmer — Orthogonality; A Philosophy of Software Design — Information Hiding and Leakage.

Consequence: A user's `.curlrc` can enable insecure TLS or redirects. Compose variables can select unrelated configuration or pass release credentials into a build, so local tool settings change release behavior despite the documented contract.

Remedy: Make `curl -q` the mandatory invocation prefix and set request behavior explicitly. Resolve Compose from the captured file with an empty env file and no inherited `COMPOSE_*` or Forgejo credentials. Use the same resolved configuration for the build. Test hostile curl and Compose settings.

Status: Addressed in plan Steps 2, 3, and 5 and acceptance criteria.

**R6: Domain Model Distortion — A mutable image alias is treated as build identity**

Symptom: Step 3 builds the shared configured reference `baikal-local:0.12.1` and inspects that reference afterward to identify the built image.

Source: Domain-Driven Design — Entity identity versus descriptive attributes; Code Complete — explicit invariants and error-handling discipline.

Consequence: Another build can replace the alias between build completion and inspection. The release can then record an image ID that does not belong to its captured source commit.

Remedy: Build under a per-run local image reference through temporary resolved Compose configuration. Inspect that unique reference, capture its immutable image ID, and apply the configured local alias using that ID. Use the captured ID in the release and clean up only the temporary reference. Test a competing update to the configured alias.

Status: Addressed in plan Steps 3 and 5, acceptance criteria, and decisions.

## Summary

All three findings are accepted and incorporated into `2-plan.md`. The revisions preserve the one-command interface while making repository identity, configuration isolation, and image provenance explicit.

R1, R3, R4, and R5 produced no additional supported findings. Direct CLI orchestration and focused disposable fixtures are appropriate here; no generic framework or domain-object hierarchy is warranted. The Quick Test Check is skipped because this change contains planning documents only. No implementation tests were run.

The score describes the original plan, not implemented software. The revised plan is ready for implementation; real Docker and Forgejo verification still require the tools and connection settings listed in the plan.
