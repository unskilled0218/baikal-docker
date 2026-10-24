# plan

- [plan](#plan)
  - [scope](#scope)
  - [Implementation Plan](#implementation-plan)
    - [1. Confirm target and prepare private access](#1-confirm-target-and-prepare-private-access)
    - [2. Inventory the existing package without mutation](#2-inventory-the-existing-package-without-mutation)
    - [3. Apply only the intended association](#3-apply-only-the-intended-association)
    - [4. Verify association and preserve content](#4-verify-association-and-preserve-content)
    - [5. Record the operation and focused documentation](#5-record-the-operation-and-focused-documentation)
  - [Acceptance Criteria](#acceptance-criteria)
  - [Risks And Decisions](#risks-and-decisions)

## scope

Associate the existing `git.lan/dev/baikal-docker` container package with the same-owner `dev/baikal-docker` Git repository so it appears in that repository's Packages tab. This is a one-time package metadata operation, not a build, release, deployment, registry retag, or automatic association feature in the publisher.

Planning used anonymous reads only. Gitea reports version `28.2.0`; `GET /api/v1/repos/dev/baikal-docker` identifies repository ID `1`, full name `dev/baikal-docker`, and `has_packages: true`. The public repository Packages page reports no packages. Anonymous owner-package inventory returned `401`, so package existence and current association are not established. No real token was read and no remote mutation occurred during planning.

The installed server's `/swagger.v1.json` confirms base path `/api/v1`, package owner inventory, package-version/file reads, and `POST /packages/{owner}/{type}/{name}/-/link/{repo_name}`. Its link response is `201` with an empty body. There is no repository-package listing API in this specification; use the package's `repository` metadata plus the repository UI to verify association.

## Implementation Plan

### 1. Confirm target and prepare private access

- Read `scripts/release.json` and require the intended origin `https://git.lan`, owner `dev`, package type `container`, package name `baikal-docker`, and repository `dev/baikal-docker`. Re-read repository metadata during execution; require matching owner/full name, an available Packages tab, and the expected repository ID or stop to review any changed identity.
- Use the configured private token file `~/.config/git/token`, or the existing `GIT_TOKEN` file-path override. Keep `GIT_USERNAME` semantics unchanged where existing credential helpers need a login; API authentication uses the token header, not Git's display name. Require a readable, user-owned, non-symlink regular token file outside the project with private permissions. If the file or required package/repository access is unavailable, stop and tell the user what access is needed; never provision credentials or broaden scopes automatically.
- Reuse existing standard-library credential and bounded HTTP helpers where suitable, with a run-owned temporary settings capture, rather than adding a second HTTP/security framework. Do not invoke `release.sh` without arguments, Docker login, source publication, or the release state machine to perform the association.
- Keep HTTPS verification enabled, disable ambient curl configuration and redirects, and send authentication only to the fixed intended origin. Do not put token values in shell arguments, environment assignments, URLs, logs, task records, or Git. Use private temporary header/config files and remove only run-owned credential material on exit. No administrator privileges or system trust changes are part of this task.

### 2. Inventory the existing package without mutation

- Authenticated `GET /api/v1/packages/dev?type=container&q=baikal-docker&limit=100&page=<n>` must return a complete paginated inventory, ending with a confirmed empty page. The name query is only a filter: select exact owner/type/name matches, not substring matches or other owners' packages. Treat `401`, `403`, malformed data, incomplete pagination, and exhausted budgets as unavailable evidence, never as an unlinked or absent package.
- Use the existing HTTP/body bounds and a bounded inventory budget: at most 1,002 pages, 100,000 records, 64 MiB cumulative response data, and 600 seconds. Apply individual read deadlines and refuse over-limit responses before parsing prefixes or granting mutation permission.
- Require at least one existing matching package version. Capture its version IDs, names, version strings, owner identity, and current repository association. For every matching version, read the documented package/version and files endpoints using properly encoded path components; record content identifiers, file names/sizes, and SHA-256 values for later comparison. Do not pull images or authenticate to the Docker registry merely to inspect this metadata.
- Classify the association consistently across all observed versions. If already associated with repository ID/full name `1`/`dev/baikal-docker`, take the no-write path and verify it. Require an explicit server-supported unassociated representation, normally `repository: null`, before preparing a link; missing fields or insufficient visibility into an existing association are not permission to overwrite it. If associated with another repository, contradictory across records, or ambiguous, stop and request explicit reassignment review before any change. Do not unlink a foreign association automatically.
- If the package is absent, report the blocker rather than building, pushing, importing, or creating content. The user requested connecting an existing package, not producing a replacement image.

### 3. Apply only the intended association

- Coordinate a short exclusive window for package metadata/content writers so before/after comparisons are meaningful. Re-read the target repository identity and package association immediately before mutation; stop if either differs from the reviewed preflight state. This is an operational check, not a claim of server-side compare-and-swap.
- For an existing, unassociated matching package only, issue `POST https://git.lan/api/v1/packages/dev/container/baikal-docker/-/link/baikal-docker`. The final component is the repository name, not `dev/baikal-docker`; the owner is already in the route. This endpoint links the package as a whole, not one tag/version. Send no replacement image, version payload, or release metadata.
- Expect `201` with an empty body and do not attempt to JSON-decode that empty success response. Reject unexpected statuses. Send no DELETE/unlink request, package transfer, registry push/tag update, release edit, Git tag push, or visibility/ownership change.
- Do not blindly retry the POST after transport failure or an uncertain response. Perform fresh read-only verification: matching intended association and unchanged content can confirm an accepted operation. If evidence remains missing, foreign, or inconsistent, record the uncertain outcome and stop without rollback, unlinking, or automatic repair. Every later attempt must start with fresh state classification.

### 4. Verify association and preserve content

- Freshly re-list every exact matching version and re-read version/file metadata. Require repository ID `1` and full name `dev/baikal-docker` on the matching package records, unchanged owner/type/name, and the same version/file identities, sizes, and SHA-256 values captured before the operation.
- Verify `https://git.lan/dev/baikal-docker/packages` now lists the intended package, using an appropriately authenticated view if visibility requires it. API association is authoritative metadata; if the UI cannot be verified in the available environment, record that limitation rather than claiming the Packages-tab outcome is complete. Never change package visibility to make an anonymous check pass.
- Preserve existing images, tags/version names, content digests, release attachments, source history, and deployment configuration. If versions/content change during the verification window, report the mismatch for investigation; do not delete or restore anything automatically.
- Handle the already-linked case as successful verification with zero mutation. Check decision handling for absent/unauthorized/foreign-associated state, empty `201`, and lost-response reconciliation through controlled response fixtures or read-only classification checks where useful. This does not require a new committed automation suite when no application/tooling code is changed.

### 5. Record the operation and focused documentation

- During implementation, record the target repository identity, exact package/version identities, prior/final association, content-preservation checks, HTTP outcome classification, UI result, and any permission/environment blockers in `tasks/5-connect-package-to-repository/4-implemented.md`. Include only credential-free evidence, never authentication headers or raw secret-bearing responses.
- Add a short `docs/package-association.md` describing this one-time operation, private access, state checks, verification, and refusal of foreign reassignment. Link it from `docs/release.md`; update the README's existing release-documentation description only as needed to make association instructions discoverable. Add tables of contents for all headers in created Markdown files.
- Keep the publisher's explicit no-package-reassignment policy. Clarify that this separately authorized metadata operation does not add linking to every future publication and does not repair old release transactions.
- Leave `VERSION` at `0.3.1`, protected release settings/scripts, historical release notes, Dockerfile, Compose image pin, and application behavior unchanged: no software/image release is being produced. Record documentation/operational changes without inventing a new image version or source publication.
- Run Markdown link/heading checks and `git diff --check`. Do not rerun the unrelated fifteen-minute publication suite or rebuild images solely for an association/docs operation. If persistent runtime code unexpectedly becomes necessary, stop and revise the scope/testing/version decision rather than silently expanding this task. Commit relevant documentation/evidence only; do not push Git changes or invoke publication automatically.

## Acceptance Criteria

- The exact existing `dev`/`container`/`baikal-docker` package is associated with repository ID `1`, `dev/baikal-docker`, and appears in that repository's Packages tab, or an explicit blocker/verification limitation is recorded instead of claiming success.
- An already-correct association performs no write. Missing/unauthorized/foreign-associated or inconsistent state never authorizes automatic creation, unlinking, or reassignment.
- The only intended remote mutation is the same-owner package-link POST after authenticated preflight and immediate rechecks. Lost responses are resolved by reads, not blind retries or rollback.
- Existing version/file identities, sizes, SHA-256 values, ownership, visibility, registry tags, release assets, source history, and deployment selection are preserved. No builds, registry logins/pushes, release creation, or application deployment occur.
- Credential handling retains private file-path overrides and verified same-origin HTTPS without logging token contents. The implementation record distinguishes verified API metadata, UI evidence, no-op behavior, and uncertain outcomes.
- Focused documentation and task evidence are committed with no runtime publisher changes or unnecessary version bump. Planning itself performs no authenticated operation or mutation.

## Risks And Decisions

- The Packages tab being empty and anonymous inventory returning `401` do not prove the package exists or is unassociated. Authenticated execution must establish those facts before the link endpoint is used.
- Association is package-wide and can affect how all versions are presented. An existing foreign repository link requires a separate explicit reassignment decision; preserving content does not make an unreviewed reassignment harmless.
- Metadata linkage is separate from OCI labels such as `org.opencontainers.image.source`. The existing build label does not guarantee a Gitea Packages-tab association, and rebuilding labels is not the remedy for this task.
- Gitea API behavior and permissions must match the installed specification at execution time. Do not assume old Forgejo behavior, parse an empty `201` as JSON, or require additional user/profile scopes solely for account lookup.
- There is no atomic cross-request snapshot or distributed lock in this procedure. Coordinate writers, capture before/after evidence, and stop on changes or ambiguity without automatic content repair.
- This task explicitly covers the requested one-time link. A reusable linking command, automatic publisher integration, package creation/import, or reassignment policy would require a separate goal and plan.
