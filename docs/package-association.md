# Package association

- [Package association](#package-association)
  - [Scope and access](#scope-and-access)
  - [Inspect before linking](#inspect-before-linking)
  - [Default publication behavior](#default-publication-behavior)
  - [Verify and reconcile](#verify-and-reconcile)

## Scope and access

Gitea package association controls whether a package appears in a repository's Packages tab. It is separate from OCI source labels, image publication, and deployment. Linking affects the package as a whole, not just one version. Since version 0.4.0, the [publisher](release-publication.md#sequence) automatically ensures the configured association; there is no opt-in flag. It never overwrites a foreign association or repairs an ambiguous release transaction.

Targets come from the validated run-owned `scripts/release.json` capture: API owner/repository from `repository`, package name from the final `image` component, and API origin from `gitea`. Package type is `container`; image and repository basenames may differ. Repository ID and owner identity are read from the configured service and pinned for the invocation. The current configuration selects `git.lan/dev/baikal-docker` and `dev/baikal-docker`, but runtime code does not hardcode those names or a historical ID.

Use the [configured credentials](release-configuration.md#credentials): a user-owned, non-symlink regular token file outside the project with mode `0600` or `0400`. The default is `~/.config/git/token`; `GIT_TOKEN` overrides its path, not its contents. The account needs the relevant package/repository access. Missing access is a blocker, not permission to provision credentials or broaden scopes.

The publisher uses private run-owned temporary settings/header files with cleanup, verified HTTPS, bounded responses and deadlines, no redirects, and curl configuration disabled (`curl -q`). Authentication goes only to the configured origin. Never place token contents in arguments, URLs, inline environment assignments, logs, or Git. Package helpers reuse the existing credential/HTTP boundary; the generic `http()` requires HTTPS while package URL construction enforces the origin. No registry login or image rebuild is performed solely for linking.

## Inspect before linking

The supported routes were observed on Gitea `28.2.0`, under `/api/v1`. Read `GET /api/v1/repos/{owner}/{repo}` and require the configured full name/owner, a positive repository ID, and `has_packages: true`. Later checks must match the captured ID/name/owner rather than accepting replacement of the same repository name.

Read `GET /api/v1/packages/{owner}?type=container&q={package}&limit=100&page=<n>` through a confirmed empty page. The query is a substring filter; select exact owner/type/name matches and refuse malformed candidates or contradictory association records. Before a link, also read every matching version at `/api/v1/packages/{owner}/container/{package}/{version}` and its `/files` endpoint, encoding the entire version path component. Capture version IDs/strings, owner identity, creation timestamps, repository association, and each file's ID, name, size, and SHA-256. Do not pull images to obtain this metadata.

Bound each response to 4 MiB, each read to 60 seconds, and each inventory pass to 1,002 pages, 100,000 records, 64 MiB of response bodies, and 600 seconds. An exhausted budget, malformed/contradictory response, missing field, or unavailable read is not complete evidence.

- If every exact matching version already identifies the captured repository ID/full name, verify without a link write.
- Only explicit unassociated state, normally `repository: null`, permits the link. Missing association fields or insufficient visibility do not establish this state.
- Stop for `401`/`403`, foreign association, inconsistent records, or incomplete inventory. Only a complete successful empty inventory establishes absence. Absence may precede a normal fresh staging push, but it is a refusal after prepared-image verification or on the completed path. Never create/rebuild content merely to work around a linking blocker.

## Default publication behavior

Serialize all repository/image/package writers externally before publication. The checkout-local lock is not a distributed lock. The publisher rechecks target identity, association, content evidence, and committed source before linking. These reads are not server-side compare-and-swap and cannot protect against an uncoordinated administrator.

For fresh publication, the first ordinary staging push may create the package. After staging reuse/build and image verification, association must be correct before Git tag push, promotion, and release creation. For an explicitly unassociated package, the publisher sends one bodyless `POST /api/v1/packages/{owner}/container/{package}/-/link/{repo_name}`. The final path component is only the repository basename. Expected success is `201` with an empty body, which is not JSON-decoded. An already-correct association needs no POST.

Completed retries first validate exact current-format tag/source/config/scripts, notes, bound image, and `latest`. A correct link makes the retry fully read-only. An explicitly unassociated package permits one metadata-only link followed by fresh verification; no staging lookup, login, build, tag push, promotion, or release POST occurs. Missing/foreign packages and invalid/partial publications grant no repair authority. New scripts cannot adopt historical releases with different script/config identities.

Linking itself sends no unlink/DELETE request, replacement image/version payload, registry push/retag, release edit, source push, visibility change, or deployment command. Normal fresh publication still performs its intended staging and `latest` updates. Later association drift stops further mutations rather than triggering another link within the invocation.

## Verify and reconcile

After a link, freshly enumerate all matching versions and files. Require the captured repository ID/full name on every version, unchanged owner/type/name/version identities and creation timestamps, and identical file IDs, names, sizes, and SHA-256 values. Compare complete sorted inventories rather than a sample or only `latest`. This equality applies around linking, not across the normal publication's image build or alias promotion.

Runtime success verifies API association and prints its repository/Packages URL; it does not scrape HTML or claim a browser check. For live UI acceptance, inspect [the repository's Packages page](https://git.lan/dev/baikal-docker/packages), using an authenticated view if required without changing visibility. Distinguish API evidence from UI evidence in operational records.

An uncertain POST response requires fresh reads, not an automatic retry. Correct association with unchanged content can confirm the intended state even after a lost response. Otherwise record uncertainty and stop without rollback or repair. A later attempt starts with a new complete preflight. Record unexpected HTTP statuses and content mismatches for investigation, even if some desired state is visible.

The private run result distinguishes already-linked/no-write, linked/verified, and reconciled transport outcomes; failures report the current phase without rollback. Preserve content across linking, ownership, visibility, existing releases, and deployment selection. Metadata hashes verify API-reported file identity, not an independent download and rehash of image bytes. A valid association may remain after a later publication failure; it does not authorize tag-only/release-only recovery.

Task 5's separately authorized one-time operation linked the existing live package and verified its UI before this automation existed. That historical result is recorded in `tasks/5-connect-package-to-repository/4-implemented.md`; implementing the new default does not relink or publish against the live service as a test. Do not run the full publication command solely to change an unrelated or old-format package.
