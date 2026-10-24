# Release verification

- [Release verification](#release-verification)
  - [Local checks](#local-checks)
  - [Safeguard migration map](#safeguard-migration-map)
  - [Evidence boundaries](#evidence-boundaries)

## Local checks

```sh
python3 -B -m unittest discover -s tests -v
for script in scripts/*.sh; do bash -n "$script"; done
./scripts/release.sh --help
./scripts/release.sh --validate
docker compose config --quiet
docker compose -f docker-compose.dev.yml config --quiet
git diff --check
```

Tests use disposable Git repositories, fake command ports, and temporary files. The native discovery tests use the installed real Docker CLI with disposable handshake-compatible plugins and a nonexistent daemon socket. They verify config-local precedence, competing plugin selection, isolated selection, executable replacement, and fallback evidence; fake Docker does not substitute for this gate. Missing Docker skips native discovery tests and leaves N2 unverified, even when the remaining suite passes.

For quick association iteration, run `python3 -B -m unittest tests.test_package_association tests.test_release_https -v` before the full suite. Helper tests exercise actual parsing, budgets, identity/state checks, real committed-source proof, and content comparison through an HTTP seam. CLI fixtures cover first push, link-before-tag ordering, existing/no-op/foreign states, completed metadata-only linking, staging reuse, lost responses, and later source/association drift. Shared no-write assertions include package-link POST. A real local HTTPS test checks bodyless POST/empty `201`; existing trust and redirect negatives remain required. The full suite remains the merge/release gate and previously took approximately fifteen minutes.

Source regressions cover both hidden index flags for every protected input, independent blob equality, missing/unsafe/oversized blobs, single-read parsing/hashes, and captured settings for authentication/registry reads. Later hidden changes stop build, tag publication, or release creation while preserving earlier accepted effects. A second clean checkout verifies a valid fixture publication without login or remote mutations. The outside-Git case protects the intentionally weaker, file-only `--validate` contract.

Docker selector tests distinguish explicit positional/flag selectors from conflicting environment/current state. A fixture changes saved builder selection after preflight; committed disposable mutations removing the build or promotion pin must fail at the wrong-builder boundary, not at dirty-source validation. Context tests separately compare native CLI metadata and the production connection helper with the adapter's rules, before/after credential-free isolation. Test certificate generation is shared with the real HTTPS suite; no real user keys are used.

The no-argument release command must never be run against the production project as a test. Application smoke checks use separately tagged local images and disposable containers without production bind mounts. Live publication needs separate authorization and an agreed clean pushed source/version.

## Safeguard migration map

- Legacy `registry_security()` and `DestinationTests.test_daemon_security_metadata_and_insecure_targets` map to `release-data.py:registry_security()`, `RegistrySecurityTests`, and publication-preflight refusal tests. Explicitly insecure entries, insecure CIDRs, missing metadata, DNS failure, and remote-daemon ambiguity remain refusals. Independent BuildKit drivers and overrides are conservatively refused when effective trust cannot be proven.
- Legacy destination/source checks map to strict configured target scope, singular effective origin destinations, clean pushed `main`, committed notes/snapshot checks, and wrong-remote/main/multiple-destination tests. The new restricted origin schema intentionally no longer supports API URL base paths or prerelease project versions.
- Legacy token/configuration tests map to strict settings and private regular-file token checks, unsupported-option refusals, ignored-secret snapshot tests, private login/state assertions, and cleanup/signal tests. Git author names no longer select registry logins.
- Legacy TLS tests map to real curl HTTPS negative/positive tests and same-origin bearer-realm tests. Simulated daemon trust policy is tested independently; it does not certify native daemon/BuildKit TLS.
- Legacy orchestration/failure tests map to fresh/completed/ambiguous state classification, staging reuse, exact annotation identity, bounded inventory/command data, lost-response reconciliation, and tag/alias guard tests. N1 adds predecessor reversion after confirmed promotion. N2 adds native plugin identity/isolation tests.
- Archive saving/loading/checksum internals, attachment replacement, and destructive re-release tests remain retired because those operations no longer exist. Version 0.4.0 restores narrowly scoped package-linking tests for the new default without restoring foreign reassignment or destructive recovery. Historical loading remains documented, and old tags/releases and `dist/` files are not removed.
- Baïkal-specific tests protect checksummed Dockerfile defaults, allowed build inputs, unchanged deployment pin, mounts, port, health check, and absence of duplicated Compose build arguments. Real PHP/Apache smoke checks are separate from fixture orchestration.

## Evidence boundaries

Native plugin discovery was exercised using Docker CLI 29.9.2 and installed Buildx v0.38.1, with daemon-free disposable plugins for competing-candidate scenarios. This proves client discovery behavior, not general version compatibility or live registry publication.

Context conformance on Docker CLI 29.9.2 confirmed that a host override wins over an environment-only named/default context, while a named context without a host and a config-selected context preserve their endpoint. The native `--context` flag remains distinct and wins in the explicit-flag probe. This corrects an additional earlier fixture assumption uncovered during implementation; production routing was not changed to match the old plan's precedence claim. TCP tests inspect disposable CA/client metadata without a daemon TLS handshake. Missing Docker/OpenSSL leaves native context conformance unverified, independently of unit/fake-port results.

The supported trust boundary is a running single-node native `docker` builder whose endpoint matches the selected daemon. `docker-container`, remote, and Kubernetes builders are blocked rather than inferring effective trust from a possibly changed configuration file. Configured TLS, emulation/runtime results, and real publication are distinct evidence categories. Record actual command results and missing environments in the task's implementation report; never relabel unavailable checks as passing.
