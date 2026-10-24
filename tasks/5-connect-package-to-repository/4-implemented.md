# Implementation results

- [Implementation results](#implementation-results)
  - [Outcome and changes](#outcome-and-changes)
  - [Operation and safety](#operation-and-safety)
  - [Content preservation evidence](#content-preservation-evidence)
  - [Verification](#verification)
  - [Limits and version decision](#limits-and-version-decision)

## Outcome and changes

- Implemented on the new branch `5-connect-package-to-repository`, created from `main` at `6ceaba0`. The exact existing `dev`/`container`/`baikal-docker` package is now linked to repository ID `1`, `dev/baikal-docker`. Owner ID remains `1`, login `dev`; the repository remains public with `has_packages: true`.
- The repository's public [Packages page](https://git.lan/dev/baikal-docker/packages) now lists `baikal-docker`, links to `/dev/-/packages/container/baikal-docker/latest`, and identifies `dev/baikal-docker` as its repository. This is verified UI evidence, not just inferred API state.
- Added [package association documentation](../../docs/package-association.md), linked it from [release documentation](../../docs/release.md), and updated the README's existing documentation description. No persistent runtime tooling was added or modified.

## Operation and safety

- Re-read the installed Swagger specification: Gitea `28.2.0`, API base `/api/v1`, the owner inventory/version/files GET routes, and the package-wide link POST with empty `201` success. Reconfirmed the configured exact origin, repository, and image; verified target repository identity using authenticated reads.
- Reused the existing `auth()`, `http()`, bounded subprocess capture, and duplicate-field-rejecting JSON decoder from `scripts/release-data.py` through a disposable operator script outside the repository. Applied a private umask and run-owned temporary directory/settings capture. Credential files were removed on context exit after both live invocations. Tokens were not printed, placed in process arguments, or committed. No Docker or registry authentication was invoked.
- The initial authenticated inventory found four versions, each with explicit `repository: null`. Every matching version's detail and complete file list agreed with the owner inventory. Pagination continued to an empty page; HTTP responses and cumulative records/bytes/time were bounded. Initial metadata response bodies totaled 31,891 bytes.
- The user explicitly confirmed a quiet writer window before mutation. Immediately before POST, a new complete repository/version/file snapshot exactly matched the captured preflight. The operation did not assume an atomic server transaction.
- Sent exactly one bodyless `POST https://git.lan/api/v1/packages/dev/container/baikal-docker/-/link/baikal-docker`. It returned HTTP `201`, zero response-body bytes. No JSON decoding of the empty body, retry, DELETE/unlink, rollback, or content mutation occurred.
- Fresh post-operation reads confirmed all four versions identify repository ID `1` and full name `dev/baikal-docker`. The complete compared metadata was identical except for the intended association. The UI check then confirmed the package appears in the repository.

## Content preservation evidence

All versions retain owner ID `1`, login `dev`, name `baikal-docker`, and type `container`. All 44 file records retain their IDs, names, byte sizes, and API-reported SHA-256 values. Exact version identities and manifest evidence follow; these are existing versions, not versions created by this operation.

- Version ID `27`: `sha256:6c8c6e3ef14dc0522da2e2e2b1a98be5b019e155f91bcbb83d0d39db39a580c6`; created `2026-10-24T18:59:05+09:00`. Its 21 file IDs are `168` through `188`, totaling 182,693,872 bytes. File `188`, `manifest.json`, remains 4,081 bytes with SHA-256 `6c8c6e3ef14dc0522da2e2e2b1a98be5b019e155f91bcbb83d0d39db39a580c6`. The canonical complete file-list SHA-256 remains `01672f91df8054628eae459a60d4bf0ec0243fe3fb152f8831694890a35e377e`.
- Version ID `28`: `sha256:a83cb7e55e46fef6ad42c6b3df002ad49271f7b3385c7931a4cb4af7a536b6ed`; created `2026-10-24T18:59:05+09:00`. Its 21 file IDs are `189` through `209`, totaling 176,093,362 bytes. File `209`, `manifest.json`, remains 4,080 bytes with SHA-256 `a83cb7e55e46fef6ad42c6b3df002ad49271f7b3385c7931a4cb4af7a536b6ed`. The canonical complete file-list SHA-256 remains `d37acd526fe5c601ea46ad2ee0cfab557a2fedbbe7670c7529d7f3f1c9989bec`.
- Version ID `29`: `rt-0.3.1-812e59e7ad860a57f4beb19b1c855fd89215286f-eaed2e797a06dcb4f4bf16b22b4333335ed8182a727636d2494720635e98cbf9`; created `2026-10-24T18:59:06+09:00`. File `210`, `manifest.json`, remains 647 bytes with SHA-256 `58c993eb6750b0bcbe3effe5046052372fcdec58edc158ded03e251f7bcff738`. The canonical complete file-list SHA-256 remains `bc2d5b67c1edac1df6f62420f6a68c75c2981220acef6b4b711ef4bab26c0fe4`.
- Version ID `30`: `latest`; created `2026-10-24T18:59:11+09:00`. File `211`, `manifest.json`, remains 647 bytes with SHA-256 `58c993eb6750b0bcbe3effe5046052372fcdec58edc158ded03e251f7bcff738`. The canonical complete file-list SHA-256 remains `ebc27394236cc2b454fca9541e6da7b007404f61991f68cb83411997ddf8075e`.

The credential-free full projected snapshots remain in temporary operator storage, `/tmp/opencode/task5-before.json` and `/tmp/opencode/task5-after.json`; they are not guaranteed durable artifacts. Their SHA-256 values are respectively `ebecd57c373cd311288e755f08e185249d6cafa56bea0b8a5145ea188d1ad69f` and `e87981bd792b71a63ae75b5b9947b4677fe388e8b287ec2e863b605673e9ee62`.

After removing the snapshot's top-level `state` and each version's `repository` field, both canonical snapshot hashes are `d3bad4fe1116040fa436bdd468d5e525f84cd94a91fff5c653b2c337b16fd93c`. Canonical encoding uses Python `json.dumps(sort_keys=True, separators=(',', ':'), ensure_ascii=True)`; version/file lists are sorted by ID. Each file projection includes `id`, `name`, `size`, and `sha256`. Direct structural equality, not only aggregate hashes, was checked before recording these results.

## Verification

- Live authenticated preflight, complete immediate recheck, single empty-success POST, and complete read-only post-verification passed. The only compared state change was `repository: null` to the intended repository on all four versions. The subsequent public UI check passed.
- Nine disposable controlled checks passed in 0.009 seconds: absent package refusal; foreign association refusal; missing/inconsistent association refusal; unauthorized read refusal; empty `201` without body decoding and exactly one POST; already-linked zero-write behavior; lost-response reconciliation without retry; changed-preflight refusal; and content-mismatch refusal without rollback. Controlled tests mocked authentication and HTTP/session boundaries and did not contact or mutate the real package.
- Markdown contents entries, local links, and heading fragments passed for all four changed Markdown files. `git diff --check` passed. Verified that version/runtime/release/deployment inputs remain unchanged and no run-owned task-5 credential directory remains. Runtime, image-build, and full publication-suite tests are intentionally not rerun for this metadata/documentation-only change.

## Limits and version decision

- Root `VERSION` remains `0.3.1`, consistent with the approved plan and existing maintainer-tooling release. No code/image change or new software release warrants a version bump. Release settings/scripts, historical notes, Dockerfile, Compose image selection, and application behavior remain unchanged.
- No image build/pull/push, registry login, tag edit, release/asset creation or change, ownership/visibility change, source push, or deployment occurred. Preservation evidence directly covers the complete observed version/file metadata; unchanged release assets and image bytes were not independently downloaded and rehashed. They were outside the link operation and no write targeting them was sent.
- Writer coordination and immediate checks reduce races but do not create atomic cross-request snapshots or server-side compare-and-swap. Future package or repository changes require fresh inspection; no automatic association feature was added to publication. The one-time requested outcome is complete, with no outstanding permission or UI blocker.
