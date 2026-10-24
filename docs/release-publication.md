# Publication and recovery

- [Publication and recovery](#publication-and-recovery)
  - [Sequence](#sequence)
  - [Retry states](#retry-states)
  - [Limits](#limits)
  - [Reference and local changes](#reference-and-local-changes)

## Sequence

After [configuration](release-configuration.md), commit the version/settings/notes and application changes, run application checks, and push clean `main` separately. `./scripts/release.sh` publishes real changes; it is not a test or deployment command. Effective origin fetch/push destinations must each be singular and match the configured target, and remote `main` must equal local HEAD.

The command takes a checkout-local lock, captures one source commit, and compares protected input bytes with that commit independently of Git index status. It then verifies plugin/builder/transport evidence, checks pushed `main`, constructs private Docker configuration, rechecks selection/source inputs before credentials, and reads complete bounded tag/release inventories using the validated settings capture. Serialize all writers to this repository/image externally: a checkout lock is not a distributed lock.

For a fresh version it captures `latest` as predecessor, verifies reusable release-specific staging or builds both platforms once from a private committed snapshot, verifies platform manifests/configuration labels and build metadata, pushes the exact deterministic annotated Git tag without force, promotes the prepared digest to `latest`, creates the committed notes-only release, and freshly verifies all results. Promotion does not rebuild. Ignored data and worktree secrets are not exported. No application container is started.

The annotation format is `container-release-bash/1`. Canonical tag identity binds source, settings/scripts, notes, platform/image digest, and predecessor. The release body stays readable project notes. Success prints version, immutable image, mutable alias, and release URL. After promotion is confirmed, later write guards accept only the prepared digest; even reversion to the original predecessor prevents release POST.

## Retry states

- No tag/release: a fresh invocation may reuse verified matching staging. If a build never became recoverable, an explicit retry may build again; there is no exactly-once journal.
- Both matching current-format tag and release: verification is read-only. It checks bound digest, notes, source/config/scripts, exact tag evidence, and final alias; it performs no staging lookup, build, tag push, promotion, or release POST.
- Tag-only or release-only: stop before publication writes. A new process cannot distinguish interruption from deletion of a completed record. Inspect exact remaining objects under the same source/config; manual completion needs separate review.
- Lost response during the running invocation: fresh evidence may confirm its own accepted tag/promotion/release without duplicating a confirmed write. Input/resource refusals never authorize continuation.
- Alias/tag/config/source/trust conflict: stop without repair. Do not rewrite tags, roll back aliases, delete records, or keep retrying with altered identity to force success.

No trap rolls back remote changes. Later failure can leave staged images, a tag, promoted alias, or release. Inspect reported phase and exact remote state before a separately reviewed manual action. Old-format releases remain historical records, not current-format ownership evidence.

## Limits

The workflow publishes one image for two platforms. It does not export image archives, attach checksums, create `v<version>` registry aliases, reassign packages, delete content, enforce retention, or update deployments. Package pullability does not guarantee association with the repository's Packages tab; any reassignment needs separate authorization.

API/index/manifest bodies are capped at 4 MiB; OCI config/token responses at 1 MiB; notes/annotations/headers at 64 KiB; Git ref output at 16 MiB. Inventories share 1,002 pages, 100,000 records, 64 MiB, and 600 seconds, requiring an empty terminal page. Reads have a 60-second deadline and builds 7,200 seconds. Complete exact-limit inputs are accepted; overflow is never parsed as partial evidence. Native plugin hashing is bounded to 256 MiB per executable. Docker build storage and arbitrary Git pack sizes are not bounded by those JSON budgets.

Cross-service operations are non-atomic. Local fixture success does not establish live API compatibility, emulator execution, remote storage behavior, or native daemon TLS. Follow [verification](verification.md) before claiming readiness.

## Reference and local changes

Baseline: [container-release-template at 1d051b36888fd64d9bfcd49e8e09f504943b6a1a](https://git.lan/dev/container-release-template/src/commit/1d051b36888fd64d9bfcd49e8e09f504943b6a1a), not moving `main`. No updater or managed installation is included.

Local changes retain Baïkal's Dockerfile and explicit target settings, default upstream build arguments, stricter local notes validation and singular origin destinations, promotion-confirmed alias guarding (reference N1), and exact native plugin preservation (reference N2). Legacy daemon-security policy is carried forward and independent builders with unprovable effective trust are refused. These restrictions deliberately favor refusal over unsupported compatibility. Tests and remaining evidence gaps are recorded separately, not hidden by upstream adoption.

Version 0.3.1 adds committed byte comparison and protected index-flag refusal, repeated mutation checks, frozen settings for authenticated reads, clean-second-checkout verification, corrected Docker context fixtures, and tests sensitive to missing builder pins. The annotation format and recovery authority are unchanged. Older script/config identities are not rewritten or adopted by the new scripts, and this update does not repair old transactions.
