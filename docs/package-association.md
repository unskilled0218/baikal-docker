# Package association

- [Package association](#package-association)
  - [Scope and access](#scope-and-access)
  - [Inspect before linking](#inspect-before-linking)
  - [Link once](#link-once)
  - [Verify and reconcile](#verify-and-reconcile)

## Scope and access

Gitea package association controls whether an existing package appears in a repository's Packages tab. It is separate from OCI source labels, image publication, and deployment. Linking affects the package as a whole, not just one version. The [publisher](release-publication.md#limits) does not reassign packages or run this procedure automatically during future releases. Association does not repair earlier release transactions.

The intended target is `https://git.lan`, owner `dev`, type `container`, package `baikal-docker`, and repository `dev/baikal-docker` (repository ID `1`). A different repository identity, foreign association, or new package requires a separate decision. Do not unlink or overwrite another repository's association.

Use the [configured credentials](release-configuration.md#credentials): a user-owned, non-symlink regular token file outside the project with mode `0600` or `0400`. The default is `~/.config/git/token`; `GIT_TOKEN` overrides its path, not its contents. The account needs the relevant package/repository access. Missing access is a blocker, not permission to provision credentials or broaden scopes.

Use private run-owned temporary settings/header files with cleanup, verified HTTPS, bounded responses and deadlines, no redirects, and curl configuration disabled (`curl -q`). Send authentication only to the exact intended origin. Never place token contents in arguments, URLs, inline environment assignments, logs, or Git. The existing credential/HTTP helpers may be reused where suitable; `http()` requires HTTPS but its caller must enforce the origin. Do not invoke the publication command or Docker login for this operation.

## Inspect before linking

Recheck the installed `/swagger.v1.json` before operating; the observed server is Gitea `28.2.0` with API base `/api/v1`. Require repository ID `1`, full name `dev/baikal-docker`, owner `dev`, and `has_packages: true` from `GET /api/v1/repos/dev/baikal-docker`.

Read `GET /api/v1/packages/dev?type=container&q=baikal-docker&limit=100&page=<n>` through a confirmed empty page. The query is a substring filter; select exact owner/type/name matches. For every matching version, read `GET /api/v1/packages/dev/container/baikal-docker/{version}` and its `/files` endpoint, percent-encoding the entire version path component. Capture version IDs/strings, owner identity, creation timestamps, repository association, and each file's ID, name, size, and SHA-256. Do not pull images.

Bound each response to 4 MiB, each read to 60 seconds, and each inventory pass to 1,002 pages, 100,000 records, 64 MiB of response bodies, and 600 seconds. An exhausted budget, malformed/contradictory response, missing field, or unavailable read is not complete evidence.

- If every exact matching version already identifies repository ID `1` and full name `dev/baikal-docker`, verify without any write.
- Only explicit unassociated state, normally `repository: null`, permits the link. Missing association fields or insufficient visibility do not establish this state.
- Stop for an absent package, `401`/`403`, foreign association, inconsistent records, or incomplete inventory. Do not build, push, import, create, transfer, or unlink anything to work around a blocker.

## Link once

Confirm a quiet window with other package/content writers. Immediately recheck repository identity, association, and the captured content inventory. Stop if they changed; these reads are not server-side compare-and-swap.

For the existing explicitly unassociated package only, send one bodyless `POST https://git.lan/api/v1/packages/dev/container/baikal-docker/-/link/baikal-docker`. The final path component is the repository name, not `dev/baikal-docker`. The documented success is `201` with an empty body; do not JSON-decode it.

Do not send an unlink/DELETE request, image/version payload, registry push, retag, release edit, source push, visibility change, or deployment command. No software version bump is needed for an association/documentation operation.

## Verify and reconcile

Freshly enumerate all matching versions and files. Require repository ID `1` and full name `dev/baikal-docker` on every version, unchanged owner/type/name/version identities and creation timestamps, and identical file IDs, names, sizes, and SHA-256 values. Compare complete sorted inventories rather than a sample or only `latest`.

Check [the repository's Packages page](https://git.lan/dev/baikal-docker/packages) for the intended package. Use an appropriately authenticated view if needed, without changing visibility. API metadata confirms the association; inability to inspect the UI remains an explicit outcome-verification limitation.

An uncertain POST response requires fresh reads, not an automatic retry. Correct association with unchanged content can confirm the intended state even after a lost response. Otherwise record uncertainty and stop without rollback or repair. A later attempt starts with a new complete preflight. Record unexpected HTTP statuses and content mismatches for investigation, even if some desired state is visible.

Keep credential-free before/after evidence and distinguish success, verified no-op, blocker, and uncertain outcome. Preserve all images, version/tag names, ownership, visibility, release assets, source history, and deployment configuration. Metadata hashes verify API-reported file identity, not an independent download and rehash of image bytes.
