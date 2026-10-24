# plan

- [plan](#plan)
  - [scope](#scope)
  - [Implementation Plan](#implementation-plan)
    - [1. Bind publication inputs to the captured commit](#1-bind-publication-inputs-to-the-captured-commit)
    - [2. Cover hidden changes and clean-checkout verification](#2-cover-hidden-changes-and-clean-checkout-verification)
    - [3. Correct Docker fixture selection rules](#3-correct-docker-fixture-selection-rules)
    - [4. Add native context and builder-pin evidence](#4-add-native-context-and-builder-pin-evidence)
    - [5. Update version and focused documentation](#5-update-version-and-focused-documentation)
    - [6. Run verification and record results](#6-run-verification-and-record-results)
  - [Acceptance Criteria](#acceptance-criteria)
  - [Risks And Decisions](#risks-and-decisions)

## scope

Resolve W1 and W2 from `tasks/3-update-build-and-publish/5-code-review.md`. W1 permits uncommitted publication settings/scripts hidden by Git index flags to produce an identity that a clean checkout cannot verify. W2 gives the Docker fake incorrect explicit-default context behavior and ignores explicit builder selectors. Keep the current Bash publication workflow and application behavior; do not publish, deploy, repair historical releases, or broaden builder support.

The current implementation reads settings/scripts from the working tree, checks cleanliness through `git status`, and builds application source from `git archive`. The fix must establish committed input identity rather than treating index cleanliness as proof. The existing real `connection()` helper correctly reported the native TCP endpoint during review; W2 does not justify replacing correct production routing with the fake's rule.

## Implementation Plan

### 1. Bind publication inputs to the captured commit

- In `scripts/release-data.py`, add one bounded committed-input validation boundary shared by initial publication preflight and subsequent source guards. Capture the commit first, require any supplied expected commit to match, and compare actual working-tree bytes with regular blobs from that exact commit, independently of index status.
- Protect `scripts/release.json`, `VERSION`, `scripts/release.sh`, `scripts/release-common.sh`, `scripts/release-data.py`, and the configured notes file. Parse configuration/version and compute hashes from the same bounded bytes that were compared; do not parse one read and hash a later unrelated read. Preserve existing field/path/type checks, configured target scope, version rules, and committed-note normalization.
- Reuse or narrowly generalize `blob()` with an explicit byte limit: keep the 64 KiB notes/configuration limit, 128-byte version limit, and existing bounded script-input allowance. Require regular committed modes, refuse missing paths, symlinks/gitlinks, overflow, and byte mismatches. Do not weaken the existing notes-specific size bound when making the reader reusable.
- Reject `assume-unchanged` and `skip-worktree` flags on protected inputs with a clear, credential-free refusal. Inspect flags using bounded, literal-path, NUL-delimited Git output; do not clear flags, rewrite the index, refresh files, or silently repair the checkout. Flag rejection supplements independent blob comparison and is not its replacement.
- Keep `--validate` strictly file-based and credential/network/state-free: it must remain usable outside a Git checkout and must not claim to prove publication-source identity. Add a local publication-source check before Docker preparation and release credential loading; it may use the existing `source(..., remote=False)` boundary through a small explicit helper action. Preserve builder checks before remote Git/authentication operations, then perform the existing pushed-main check using the same captured commit.
- Wire committed-input checks into `source()` and existing `scan()`/fresh/completed publication guards. Recheck before login, build/push, tag push, digest promotion, and release POST so a later hidden change stops the next write. Share the check instead of duplicating a protected-file list or identity policy across Bash and Python.
- Leave the `container-release-bash/1` format, canonical identity encoding, staging naming, Docker trust/plugin checks, alias transition rules, and ambiguous-state refusals unchanged. Application build inputs continue to come from the committed snapshot, not from live worktree defaults or persistent directories.

### 2. Cover hidden changes and clean-checkout verification

- Extend `tests/test_bash_release.py` with disposable-repository regressions for both index flags against each protected input. Use valid semantic changes: a different configured login, harmless comments in each script, version whitespace that still parses, and notes text retaining the expected heading. Confirm status can appear clean, then require the committed-input refusal before credentials/login/build/tag/promotion/release writes. Restore fixture files/flags only within the fixture cleanup.
- Add a direct boundary test proving byte comparison itself rejects mismatches even when the flag diagnostic is absent or bypassed in a controlled unit test. Cover missing committed inputs, unsafe committed types, and oversized content. Test the explicit policy that flagged protected inputs are refused even when their bytes currently match.
- Add a later-phase hidden-change injection after initial successful preflight. Verify that captured-input rechecks prevent the next affected mutation; if earlier writes occurred, assert they are retained without rollback, deletion, or automatic repair. Preserve separate checks for source-commit movement and runtime settings/hash changes.
- Add a positive lifecycle test: publish only committed fixture inputs, then verify the completed publication from a second genuinely clean checkout of that commit, with external fixture credentials supplied through supported path overrides. Require matching annotation/body/digest and no build, login, tag push, promotion, or release POST during completed verification. Keep fixture configuration reproducible; do not replace its tracked token path with a new per-checkout path.
- Retain existing dirty/unpushed/non-main, secret-free diagnostics, temporary cleanup, deterministic annotation, N1 alias, and N2 plugin regressions. Add an outside-Git validation case with unavailable Git/Docker/token inputs to prove the new publication check does not leak into `--validate`.

### 3. Correct Docker fixture selection rules

- Update `tests/fixtures/bash_release_ports.py:docker_selection()` so a selected `default` context uses `DOCKER_HOST` when provided, including explicit `DOCKER_CONTEXT=default`. Preserve non-default named-context precedence, implicit/configured context selection, host-only TLS flags, and relative path semantics. Return context metadata/TLS evidence consistent with that effective endpoint.
- Rename and correct `test_explicit_default_context_keeps_precedence_over_host`: explicit default plus a configured host must assert that host, not invent routing to `/var/run/docker.sock`. Keep non-default named-context precedence tests separate. Update misleading production comments or documentation about explicit default if necessary, without changing working native behavior solely to satisfy old assertions.
- Parse the production selector forms in the fake: positional `docker buildx inspect <builder>` and explicit `--builder <name>` or `--builder=<name>` on build/imagetools. Resolve explicit selectors before `BUILDX_BUILDER` and saved current selection, reject malformed/conflicting unsupported forms, and record the actually selected builder in events. Keep this a narrow command-port adapter, not a generic Docker CLI parser.
- Add direct adapter tests with conflicting explicit/environment/current selections for inspect, build, and imagetools. Assertions must distinguish these inputs; logging the environment-derived name regardless of arguments is insufficient.

### 4. Add native context and builder-pin evidence

- Extend `tests/test_docker_boundary.py` with daemon-free real Docker context conformance tests using run-owned original/private Docker configurations. Cover unset/empty/explicit default with a nonexistent Unix host socket, and explicit default with a loopback TCP host plus disposable valid CA/client material. Compare native `docker context inspect` metadata and the real `connection()` helper before and after credential-free isolation.
- Use generated temporary certificates, not real user certificates or tokens. Reuse a small certificate fixture helper if appropriate; do not call another test class's lifecycle methods as a permanent fixture API. Isolate environment variables and certificate/context metadata so inherited Docker configuration cannot make tests contact a real daemon or remote host.
- Require the native endpoint and TLS-material observations to agree with the corrected fake. Test non-default named context precedence using temporary metadata or supported local context creation without daemon access. Record the exact exercised CLI version; native client metadata is not evidence of a successful TLS handshake to a daemon.
- Add a publication selector-conflict scenario: capture one builder, then change the fixture's saved current builder after preflight. Explicit inspect/build/imagetools selectors must retain the captured builder. Make the test fail when explicit pinning is removed: use narrowly scoped script mutations in disposable committed fixture copies, or an equivalent adapter assertion that detects omission before granting a successful mutation. Never mutate production source or system plugin directories during tests.
- Keep native plugin-discovery tests and endpoint/builder-routing evidence distinct. If native tools/cert generation are unavailable, report the relevant conformance gate unverified instead of treating fake-port results as closure of W2.

### 5. Update version and focused documentation

- Bump root `VERSION` from `0.3.0` to `0.3.1` for this safety/test correction. Update the notes path in `scripts/release.json`, add `docs/releases/0.3.1.md` beginning `# Release v0.3.1`, and update the concise README version/notes link. Retain historical `0.3.0` notes.
- Update `docs/release-configuration.md`, `docs/release-publication.md`, and `docs/verification.md` to explain committed byte identity, refusal of protected index flags, local validation versus publication preflight, corrected default-context behavior, native conformance coverage, and the new regressions. Keep existing credential paths, trusted transport requirements, digest deployment instructions, and recovery limits.
- Preserve the deployment's `v0.2.0` image pin, Baïkal `0.12.1`/checksum, Dockerfile, Apache/entrypoint behavior, persistent data paths, ports, health checks, and supported native-builder restriction. No application/image rebuild is required solely for these tooling/test changes.
- During implementation, write `tasks/4-fix-release-review-warnings/4-implemented.md` with changes, exact checks, native evidence, and unresolved environment limits. Include tables of contents for every heading in created Markdown files. Do not rewrite prior task evidence or imply old published identities were repaired.

### 6. Run verification and record results

- First run targeted committed-input, index-flag, restored/second-checkout verification, corrected Docker adapter, native context, and builder-pin mutation regressions. Require explicit negative side-effect assertions, not just a nonzero exit code.
- After implementation files are stable, run `python3 -B -m unittest discover -s tests -v`, `bash -n` on both release shell files, `./scripts/release.sh --help`, `./scripts/release.sh --validate`, both Compose configuration checks when available, Markdown link/heading checks, version/settings/notes consistency, and `git diff --check`. Do not edit source/fixture files while the final full suite is running; rerun if they change.
- Use only disposable Git/image/API-shaped fixtures and daemon-free native context checks. Do not run the no-argument release command against the real project, log in to production registries, push branches/tags/images, create releases, launch the normal application service, alter user index flags, or install privileged tools. Request missing tools from the user.
- Document any skipped native gate separately from passing unit/fake tests. Commit the implementation and its results only after the required available checks finish; do not mark warnings closed while their required verification is pending.

## Acceptance Criteria

- W1's reviewed reproduction fails before credential loading/login/publication writes for both index flags, and independent committed-blob comparison also protects against hidden mismatches. All configured release inputs and executed scripts are bound to one captured commit through repeated guards.
- A valid fixture publication verifies from a second clean checkout of the same commit without remote mutations or login. Inputs, hashes, source labels, and canonical tag identity remain reconstructible from committed content plus supported external credential overrides.
- `--validate` remains local-only and works outside Git without credentials, Docker, or state creation. Publication still requires clean pushed `main`, safe settings/notes, complete inventories, and trusted builder/plugin evidence.
- W2's fake matches native default-plus-host behavior and honors explicit builder selectors over environment/current state. Selector-conflict or scoped mutation tests detect missing pins rather than passing by construction.
- Native Unix/TCP context observations, temporary TLS metadata, and before/after isolation endpoints agree; missing native tools leave W2 unverified, not silently closed. Native discovery and daemon TLS claims remain separate.
- All relevant tests/checks pass, project version/README/settings/notes agree at `0.3.1`, and focused documentation/results cover both fixes. No production publication, deployment, privileged changes, or automatic checkout/remote repair occurs.

## Risks And Decisions

- This guards trusted-operator mistakes and Git index state, not execution of deliberately malicious code by the same user. A worktree script necessarily begins executing before self-validation; do not claim a tamper-proof launcher or eliminate filesystem races through documentation alone. Use captured-byte comparison and repeated guards within the existing serialized-operator model.
- Byte identity is intentional. Checkout filters or newline conversion that change protected inputs must cause a clear refusal rather than normalization that conceals uncommitted policy. Only the existing public notes-body normalization remains supported after source bytes are validated.
- Native default-context semantics must come from observed CLI behavior, not the older plan's incorrect precedence assumption. Preserve correct production routing; tests must describe it rather than force a routing change.
- Existing current-format identities bind script/config hashes. Changing protected scripts or version invalidates adoption of older transactions by design; this task must not rewrite their tags, migrate checkpoints, or create repair authority.
- Native conformance tests require Docker CLI and OpenSSL but no daemon or real credentials. A default-context metadata probe is not proof of remote daemon TLS, plugin execution compatibility across all versions, or production publication readiness.
- Keep changes within source identity and Docker adapter evidence. Do not add a managed installer, generic plugin framework, new builder-driver support, archive exports, retention, or application upgrades.
