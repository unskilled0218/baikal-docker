# Brooks-Lint Review

**Mode:** PR Review
**Scope:** Design review of `tasks/2-multiarch-image-publication/2-plan.md` at `d83ccd2`, checked against its fresh `1-goal.md`, the existing release/API helper, Docker archive metadata, and the installed Forgejo API schema. No implementation changes.
**Health Score:** 85/100 before revisions, using balanced deductions for three warnings.
**Trend:** 80 → 85 (+5) over the last 3 PR Review records. Previous record reviewed implemented branch changes; this design-review score is not directly comparable to that implementation score.

The plan covers the requested multiarchitecture packages and downloadable image assets, but leaves three interoperability contracts incomplete; the accompanying plan revisions address them.

## Findings

### Warning

**R2: Change Propagation — New Forgejo operations need response contracts beyond JSON objects**

Location: Original plan Steps 4 and 5, especially lines 46 and 53–55; existing `scripts/release.py:96–124`.

Symptom: The plan adds package linking, attachment listing, multipart upload, and binary download, but explicitly extends only the helper's request content types. The existing helper accepts only JSON objects. The installed schema defines attachment listing as a JSON array and successful package linking as an empty HTTP 201 response; downloads are binary.

Source: A Philosophy of Software Design — Information Hiding and Leakage; The Pragmatic Programmer — Orthogonality. The adapter must own the full wire contract instead of leaving operation-specific parsing exceptions scattered through publication orchestration.

Consequence: Successful package association or asset listing can be reported as a publication failure if the current parser is reused. Alternatively, ad hoc bypasses can lose the existing status, TLS, credential, and redirect guarantees just when partial publication is hardest to recover.

Remedy: Define bounded response modes for JSON objects, JSON arrays, empty success bodies, and streamed binary downloads. Validate each expected response shape at its caller, preserve a distinct absent-resource result, and require empty-response handling for package linking. Add fixture cases for these successful forms and malformed forms before implementing the new publication operations.

Status: Accepted. Revised Steps 4, 5, and 7 specify the response contracts, complete array asset listings, and regression cases. The inspected attachment-list endpoint is unpaginated, so the revision does not invent pagination behavior.

**R6: Domain Model Distortion — Producer daemon IDs are not portable archive-load identifiers**

Location: Original plan Step 6, line 65, and identity decisions at line 102.

Symptom: The plan correctly separates engine IDs from configuration digests, but then tells consumers to tag the reported producer image ID after `docker load`. That instruction crosses daemon/image-store boundaries. The current containerd-store image ID identifies an OCI index, while a classic store identifies the runnable image by its configuration digest.

Source: Domain-Driven Design — Entity identity versus representation; Code Complete — explicit invariant validation. A daemon-local identifier is not a universal consumer handle for an exported image.

Consequence: A valid downloaded archive can load successfully on another supported Docker store and still fail the documented `docker tag <producer-id> ...` command because that producer ID does not exist on the consumer daemon. The offline-use path then fails despite matching checksums and source provenance.

Evidence: Read-only inspection of the existing saved image shows OCI index descriptor `sha256:6b03ca7b2605c3bce75f1f1ea1776838dbf340554ab68eba7e645d02671e5c96`, configuration member `blobs/sha256/3138bb0a5ae9305d32add0a4116462a5c0e7136346f8930cf05c65233f03daa8`, and a saved `RepoTags` reference. The plan already records the two different digest meanings, but its consumer instruction does not use the portable saved reference.

Remedy: Record each archive's exact saved image reference and configuration digest in the release body and retained recovery state. After loading, inspect that restored reference on the consumer daemon, verify its platform/revision/version, and tag that reference or its consumer-side ID as the local Compose alias. Do not require the consumer ID to equal the producer daemon ID. Test this with differing producer and consumer store identities.

Status: Accepted. Revised Steps 5–7, acceptance criteria, and identity decisions define the portable archive-load procedure.

**R5: Dependency Disorder — Registry TLS depends on different processes without executable trust rules**

Location: Original plan Steps 1, 6, and 7, especially lines 20, 63, and 71–75; trust decision at line 100.

Symptom: The plan acknowledges separate curl, Docker CLI, and daemon trust stores, but leaves custom client trust as an unspecified "explicitly supported CA environment setting." Registry TLS failures are primarily modeled through the Docker fake, while the real HTTPS fixture verifies curl. No explicit preflight rule rejects a daemon configured to treat the target registry as insecure.

Source: Clean Architecture — explicit boundaries between policy and infrastructure; The Pragmatic Programmer — Orthogonality. Verified registry transport depends on the CLI and daemon adapters, not on the API adapter's successful CA validation.

Consequence: `FORGEJO_CA_CERT` can work for release uploads while registry inspection fails against the same custom CA. Conversely, a daemon's insecure-registry configuration can undermine the stated verified-TLS requirement even though curl and command flags appear secure. Fake command failures do not prove the real Docker CLI honors certificate and hostname verification.

Remedy: Define custom Docker CLI trust explicitly with a publishing-only `SSL_CERT_FILE` setting pointing to the validated PEM bundle, retain normal verification, and test this with the actual Docker registry-inspection client against a local HTTPS OCI-shaped fixture. Leave daemon CA installation to the user, inspect daemon registry security settings before building, reject insecure target configurations or unresolved security status, and record daemon TLS checks as performed or unavailable rather than inferring them from curl tests.

Status: Accepted. Revised Steps 1, 6, and 7 and the trust decision define client wiring, daemon preflight, and real-client TLS checks.

## Verification And Tradeoffs

- Read-only `https://git.lan/swagger.v1.json` inspection confirms that asset listing returns `AttachmentList`, a JSON array, and package linking returns HTTP 201 with `APIEmpty`.
- Read-only `docker image save baikal-local:0.12.1` inspection was streamed without creating an archive file. It confirmed the saved OCI index/configuration distinction and restored image reference. The first content-addressed layer's bytes match its member digest; the planned content-addressed validation is supported by this observed format.
- No builds, image loads, package/tag/release publication, dependency installation, or implementation fixes occurred during this review.
- Quick Test Check is skipped because this is a planning-document review, not a production-code diff. Proposed verification was evaluated for the actual wire and storage boundaries above; no implementation test suite was rerun.
- R1, R3, and R4 produced no additional supported findings. Keeping a single release command and frozen per-platform builds is cohesive; temporary registry credentials, staging references, and retained recovery archives serve concrete isolation and partial-publication needs rather than speculative generality.
- Existing-tag rechecks cannot provide compare-and-swap registry semantics. The original plan already states that concurrency limitation and does not claim atomic publication, so it is not counted again as a finding.

## Summary

All three findings are accepted and addressed in `2-plan.md`. The revised plan makes successful API responses, archive consumer identity, and registry trust independently testable while retaining the requested build-before-publication ordering.

The 85/100 score describes the original plan, not the revised design or implemented software. The revised plan is ready for implementation; real registry permissions, daemon trust, both-architecture execution, and end-to-end asset loading must still be verified during that stage.
