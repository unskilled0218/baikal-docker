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

The no-argument release command must never be run against the production project as a test. Application smoke checks use separately tagged local images and disposable containers without production bind mounts. Live publication needs separate authorization and an agreed clean pushed source/version.

## Safeguard migration map

- Legacy `registry_security()` and `DestinationTests.test_daemon_security_metadata_and_insecure_targets` map to `release-data.py:registry_security()`, `RegistrySecurityTests`, and publication-preflight refusal tests. Explicitly insecure entries, insecure CIDRs, missing metadata, DNS failure, and remote-daemon ambiguity remain refusals. Independent BuildKit drivers and overrides are conservatively refused when effective trust cannot be proven.
- Legacy destination/source checks map to strict configured target scope, singular effective origin destinations, clean pushed `main`, committed notes/snapshot checks, and wrong-remote/main/multiple-destination tests. The new restricted origin schema intentionally no longer supports API URL base paths or prerelease project versions.
- Legacy token/configuration tests map to strict settings and private regular-file token checks, unsupported-option refusals, ignored-secret snapshot tests, private login/state assertions, and cleanup/signal tests. Git author names no longer select registry logins.
- Legacy TLS tests map to real curl HTTPS negative/positive tests and same-origin bearer-realm tests. Simulated daemon trust policy is tested independently; it does not certify native daemon/BuildKit TLS.
- Legacy orchestration/failure tests map to fresh/completed/ambiguous state classification, staging reuse, exact annotation identity, bounded inventory/command data, lost-response reconciliation, and tag/alias guard tests. N1 adds predecessor reversion after confirmed promotion. N2 adds native plugin identity/isolation tests.
- Archive saving/loading/checksum internals, attachment replacement, package-linking, and destructive re-release tests are intentionally retired because those operations no longer exist. Historical loading remains documented, and old tags/releases and `dist/` files are not removed.
- Baïkal-specific tests protect checksummed Dockerfile defaults, allowed build inputs, unchanged deployment pin, mounts, port, health check, and absence of duplicated Compose build arguments. Real PHP/Apache smoke checks are separate from fixture orchestration.

## Evidence boundaries

Native plugin discovery was exercised using Docker CLI 29.9.2 and installed Buildx v0.38.1, with daemon-free disposable plugins for competing-candidate scenarios. This proves client discovery behavior, not general version compatibility or live registry publication.

The supported trust boundary is a running single-node native `docker` builder whose endpoint matches the selected daemon. `docker-container`, remote, and Kubernetes builders are blocked rather than inferring effective trust from a possibly changed configuration file. Configured TLS, emulation/runtime results, and real publication are distinct evidence categories. Record actual command results and missing environments in the task's implementation report; never relabel unavailable checks as passing.
