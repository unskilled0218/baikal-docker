# Release configuration

- [Release configuration](#release-configuration)
  - [Files and commands](#files-and-commands)
  - [Committed publication inputs](#committed-publication-inputs)
  - [Credentials](#credentials)
  - [Tools and trust](#tools-and-trust)

## Files and commands

`scripts/release.json` is strict schema-1 JSON, never shell code. Its exact fields are `schema`, credential-free HTTPS `gitea`, `repository` (`owner/name`), `image` (`host/owner/name`), `username`, `token_file`, relative regular-file `notes`, and `platforms` (`["linux/amd64", "linux/arm64"]`). Host and owner must agree; duplicate/unknown fields, unsafe paths, symlinks in active inputs, and inconsistent scopes are refused.

The configured target is `https://git.lan`, repository `dev/baikal-docker`, image `git.lan/dev/baikal-docker`, login `dev`, and token path `~/.config/git/token`. Confirm the login is the intended account before publication. It is independent of Git's author display name. Package association derives its owner/repository from `repository` and its package name from `image`; the two basenames may differ. The target repository's ID/owner and enabled Packages capability are captured and rechecked; no historical repository ID is hardcoded. Root `VERSION` supplies plain `MAJOR.MINOR.PATCH`; committed notes start with `# Release v<version>` and supply the entire public release body. Baïkal's separate upstream version/checksum live in the Dockerfile, not Compose.

```sh
./scripts/release.sh --help
./scripts/release.sh --validate
```

Validation checks local settings, paths, notes heading, and version without reading credentials, invoking Docker, contacting services, or creating locks/state. Publication takes no arguments. Old version arguments, `--build-only`, and `--rerelease` are rejected before side effects. For a local build use `docker build --tag baikal-local:check .`; this does not publish or start containers.

## Committed publication inputs

`--validate` works outside Git and does not prove that files are committed. Publication separately compares raw bytes of `scripts/release.json`, `VERSION`, the three release scripts, and the configured notes against bounded regular blobs from one captured commit. Parsing and identity hashes use the same compared bytes. Notes/configuration remain limited to 64 KiB, version to 128 bytes, and each script to 4 MiB. Git index cleanliness alone is never source proof.

Protected inputs marked `assume-unchanged` or `skip-worktree` are refused even when their bytes match. The command does not clear flags or repair the checkout. Inspect your local changes and remove flags yourself only when appropriate, then commit/push the intended inputs. Checkout filters or newline conversion that change protected bytes also cause refusal; public notes-body normalization happens only after source validation.

Local source validation runs before Docker preparation, then builder checks precede remote Git checks. The same committed-input invariant is repeated before release credentials/login and publication writes. Authentication and registry/API reads use the run-owned validated settings capture, not newly edited worktree configuration. A valid completed publication remains verifiable from another clean checkout with external credential-path overrides; hidden local policy is not part of its identity.

This protects trusted operators from index-state mistakes, not a malicious launcher or concurrent same-user file tampering. Keep one operator and stable source through completion. The command does not provide a tamper-proof bootstrap or atomic cross-service publication.

## Credentials

Provision a user-owned, non-symlink regular token file outside the project with mode 0600 or 0400. It needs repository/release and package read/write permission, including repository/package reads and linking an unassociated package to the target repository. The authenticated account is not assumed to be the configured package owner. Missing access stops publication without provisioning credentials or broadening scopes. Git push authentication and SSH host trust are separate. Never commit tokens or put them in shell arguments, inline environment values, `.env`, or shell history.

`GIT_TOKEN` optionally overrides the token file path, not its contents. `GIT_USERNAME` optionally overrides the configured account. The development Compose file mounts the new token path read-only and refuses to create a missing host file. `FORGEJO_TOKEN` and `FORGEJO_CA_CERT` are no longer supported release interfaces.

Docker login receives the token on stdin. A private temporary Docker config omits ambient credentials/helpers and exposes only the captured Buildx executable plus connection metadata. Run-owned secrets are removed on exit/signals; SIGKILL cannot clean up. Inspect leftovers securely; do not delete broad temporary/cache directories.

## Tools and trust

Requires Linux/POSIX, Bash, Python 3.11+ standard library, Git, curl, Docker CLI, and Buildx. Compose is for application operation, not publication. No jq, Node, pip packages, privileged builder changes, or automatic emulation installation is used. Tests additionally use OpenSSL.

Keep system HTTPS trust enabled for Git and curl; a client-specific `CURL_CA_BUNDLE` may point to a trusted CA bundle. Docker daemon trust is configured separately by its administrator, normally under `/etc/docker/certs.d/git.lan/ca.crt`. Neither a curl CA setting nor a host certificate install configures a remote daemon or independent BuildKit instance. Docker contexts must not disable certificate verification, and host-only TCP connections require TLS verification.

Publication currently verifies only an already-running, single-node native `docker` builder advertising both platforms and using the selected Docker connection. It rejects insecure registry entries/CIDRs, unverifiable remote DNS/security metadata, overrides, and changed builder/node/trust evidence. `docker-container` is refused because an accessible config file does not prove which bytes the running daemon loaded. Remote/Kubernetes drivers are also unsupported. This is an explicit compatibility restriction, not proof that those drivers are insecure. Ask an administrator for a verifiable supported setup; do not bypass checks.

Buildx discovery uses the real CLI's client plugin inventory, not `PATH` or version-string guesses. The canonical executable path, inode/device, size, modification time, and SHA-256 must match after private-config isolation and before login/build/promotion. Selection failures or fallback stop publication. The exercised native discovery combination is Docker CLI 29.9.2 with installed Buildx v0.38.1; tests also use handshake-compatible disposable plugins to verify precedence without a daemon. Other combinations must satisfy the same evidence contract; no broad version compatibility is claimed.

Native context conformance is also exercised on Docker CLI 29.9.2. On this CLI, `DOCKER_HOST` takes precedence over an environment-only `DOCKER_CONTEXT`, including a named context; explicit default still uses the host. Without a host override, named/config-selected contexts retain their endpoint. An explicit `docker --context <name>` flag is a different interface and wins over the host in the native probe; the release workflow does not add that flag to change caller routing. Tests compare Unix and TCP/TLS metadata before/after isolation without contacting a daemon. Do not infer a TLS handshake or universal Docker-version behavior from these metadata results.
