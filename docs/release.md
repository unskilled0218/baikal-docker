# Build and release

Run commands from the project directory. See [quick start](../README.md) for running Baïkal locally.

## Requirements

Install Bash, Git, curl, Python **3.11 or newer**, tar, Docker Engine, Docker Compose v2, and Docker Buildx. Configure Docker daemon access, Git author identity, and permission to push tags to `origin`.

The selected Buildx builder must execute and load images for both `linux/amd64` and `linux/arm64`. Check it with `docker buildx inspect`. Use native builder nodes or administrator-installed ARM64 emulation on an AMD64 host. The release script selects the inspected builder explicitly; it does not install emulation, change daemon settings, or create privileged builders. Drivers that do not load the built image into the selected daemon are unsupported.

Allow enough disk space for two platform images, their uncompressed saves, compressed archives, and verification downloads. Forgejo and its reverse proxy must permit image pushes and large release attachments. Upload/download requests have a 30-minute timeout and a 120-second stalled-transfer bound.

Project version is recorded in `VERSION`, separately from Baïkal's version. Release tags use lowercase `vMAJOR.MINOR.PATCH`, optionally followed by a prerelease suffix such as `v0.2.0-rc.1`. Commit the version change before releasing. Tracked and untracked source must be clean; ignored persistent data and local `dist/` artifacts are excluded. An existing Git tag selects its tagged commit and prompts for re-release in a terminal; the default is a local rebuild. For a new Git tag, existing releases and final container version tags are rejected.

Create a Forgejo token with permission to read the repository, create releases and attachments, and read/write container packages for the repository owner. Scope names depend on the Forgejo version. Store it in `$HOME/.config/forgejo/forgejo-token`. The script uses `git config --get user.name` as the registry login username. This value must be your Forgejo account username, not a display name or organization name; the token must belong to that account.

On Forgejo 16, select **All (public, private, and limited)** access and enable `write:repository` and `write:package`. Write scopes include their read operations. No profile lookup or `read:user` permission is required. **Specific repositories** tokens cannot grant package scopes and therefore cannot run this publication workflow. After changing the stored token, export `FORGEJO_TOKEN` again before retrying.

Set the account username in this project's Git configuration if needed:

```sh
git config user.name 'your-forgejo-username'
```

Git also uses `user.name` for commit and annotated-tag author names.

## CA trust

The `.crt` must contain a PEM-encoded CA certificate or bundle that trusts Forgejo, with a certificate hostname matching the connected Git remote. HTTPS verification remains enabled.

### Install the CA

On Debian/Ubuntu, install `ca-certificates` and run these commands with administrator permissions in the environment running the release command:

```sh
cp /path/to/forgejo-ca.crt /usr/local/share/ca-certificates/forgejo-ca.crt
update-ca-certificates
```

Omit `FORGEJO_CA_CERT` when that environment's system trust already validates Forgejo.

### Use FORGEJO_CA_CERT

Alternatively, make the `.crt` available in the command's environment:

```bash
export FORGEJO_CA_CERT='/path/to/forgejo-ca.crt'
```

The script supplies the bundle to curl and to applicable Docker CLI registry commands through `SSL_CERT_FILE`. It does not pass the certificate setting or release credentials into the image build.

Docker daemon-backed login/push uses the **daemon's** trust configuration. Install the CA on the daemon host, typically as `/etc/docker/certs.d/<registry-authority>/ca.crt`, and apply the administrator-required daemon reload/restart procedure. Builders also need trust for any endpoints they contact. Neither `FORGEJO_CA_CERT` nor a client environment setting configures a remote daemon.

Installing a CA on a container's host does not update the container's trust store. Install it inside the client container, or mount the `.crt` and use its container path. Configure daemon trust separately on the Docker host. Preflight rejects a target configured as an insecure registry, a target resolving inside an insecure-registry CIDR, or unverifiable daemon security information. Remote daemon DNS requires an explicitly secure target entry or a directly verifiable IP authority.

SSH keys and SSH host-key trust for Git remain separate from HTTPS trust.

## Release

In Bash:

```bash
export FORGEJO_TOKEN="$(<"$HOME/.config/forgejo/forgejo-token")"
./scripts/release.sh v0.2.0
unset FORGEJO_TOKEN
```

Progress logs appear immediately on stderr with elapsed time. They identify preflight checks, HTTP request paths/statuses, each platform build/export, package pushes, and asset uploads/downloads. Long-running commands report their current stage every 15 seconds. The final release summary stays on stdout; tokens, authentication headers, and raw server response bodies are not logged.

### Rebuild an existing version locally

Rerun the same command when the version tag already exists:

```sh
./scripts/release.sh v0.2.0
```

In a terminal, the script asks whether to rebuild and re-release the existing version. Answer `no` (the default) for a local rebuild. The script builds the tag's commit, even if `HEAD` has moved, and keeps both local platform image references. It saves new `.tar.gz` images, checksum files, and a `build.json` source/identity summary under `dist/<tag>/<run>/`. The configured native Compose image alias is updated. This mode needs no Forgejo token or registry login and performs no package, tag, release, or asset publication. A remote-only tag is resolved from the checked Git destination and its source objects fetched if needed.

To build locally for a new version as well, use `./scripts/release.sh --build-only v0.2.0-local`. This explicit mode uses a local tag's commit when available, otherwise `HEAD`, and does not query remote tags. Each run has its own output directory; generated artifacts are ignored by Git.

### Confirm a rebuild and re-release

Answer `yes` to the existing-version prompt to rebuild the tagged source and publish it again. Forgejo credentials and package/release permissions are required. The versioned package index is replaced, the existing release metadata is updated, and matching image/archive checksum attachments are deleted and uploaded again. Unrelated attachments are retained. The Git tag's commit is preserved; conflicting local/remote tag commits are rejected.

When stdin is redirected, the default remains a local rebuild. Use `./scripts/release.sh --rerelease v0.2.0` to request the confirmation prompt explicitly; it still requires `y` or `yes`. `--build-only` skips the prompt entirely.

Re-release publication is not atomic. A later failure can leave a replaced package or missing/replaced attachments. Inspect the reported progress and retained recovery files before continuing; do not treat a partial re-release as a completed update.

Forgejo identity comes from the effective `origin` push URL. Here, `ssh://git@git.lan/dev/baikal-docker.git` selects `https://git.lan`, repository `dev/baikal-docker`, and registry image `git.lan/dev/baikal-docker:v0.2.0`. SSH remotes use HTTPS port 443 independently of their SSH port; HTTPS remotes retain their port and API base path. Registry references use only the HTTPS authority, not its URL base path. Local filesystem remotes, multiple push destinations, clone URL mismatches, and second-pass Git rewrites to another destination are rejected.

The command performs these stages:

1. Build both platforms from one captured Git archive and inspect their platform/provenance labels.
2. Save and validate both images, compress them, and compute checksums before any remote publication.
3. Push unique platform staging references, verify their runnable manifest/configuration digests, and publish the versioned AMD64/ARM64 index.
4. Verify the package is associated with the connected repository's Packages tab.
5. Push the annotated version tag, create the release, and upload four assets.
6. Download and verify the assets, index, and remotely resolved Git tag before reporting success.

Assets are named `baikal-docker-v0.2.0-linux-amd64.tar.gz`, `baikal-docker-v0.2.0-linux-arm64.tar.gz`, and one `.sha256` file for each. The release records the commit, index digest, runnable manifest digests, configuration digests, producer engine IDs, saved staging references, and compressed checksums. These digest types are distinct; producer engine IDs are not portable consumer-side load handles.

The versioned image selects the host platform automatically. Staging tags include the version, architecture, and a unique run identifier. They remain in Packages to anchor the published content and enable recovery. Preflight/rechecks avoid replacing known versions, but registry tags have no compare-and-swap guarantee; serialize publications for the same version.

The native image is tagged with the configured Compose image reference (`git.lan/dev/baikal-docker:v0.2.0`). The Compose build configuration remains the release build's source of truth; normal startup pulls the published image. Publication starts no application container and uses no production bind mounts. Build children exclude ambient Compose/interpolation variables and Forgejo credentials. Registry login uses stdin and a private temporary Docker configuration with only the selected connection/context, leaving existing Docker credentials and credential helpers untouched. Archive validation supports raw and gzip-compressed saved layers and compares their uncompressed bytes with the configuration's rootfs digests.

## Pull a package

For private packages, authenticate with a package-read token through stdin:

```bash
printf '%s' "$(<"$HOME/.config/forgejo/forgejo-token")" | docker login git.lan --username <your-login> --password-stdin
docker pull git.lan/dev/baikal-docker:v0.2.0
```

Use `docker pull --platform linux/arm64 git.lan/dev/baikal-docker:v0.2.0` for explicit ARM64 selection. Use `git.lan/dev/baikal-docker@sha256:<index-digest>` to pin the release's immutable index.

To use the published image with the existing Compose file:

```sh
docker compose pull baikal
docker compose up -d --no-build
```

## Load a release archive

Download the archive for your architecture and its checksum into the same directory:

```sh
sha256sum --check baikal-docker-v0.2.0-linux-arm64.tar.gz.sha256
gzip -dc baikal-docker-v0.2.0-linux-arm64.tar.gz | docker load
```

Loading restores the exact saved staging reference recorded in the release and archive. Inspect that reference on the consumer daemon and check its OS, architecture, revision, and version labels. Then tag the restored reference as the local alias:

```sh
docker image inspect '<saved-reference-from-release>'
docker image tag '<saved-reference-from-release>' git.lan/dev/baikal-docker:v0.2.0
docker compose up -d --no-build --pull never
```

Do not tag the producer's engine ID unless it also exists on your daemon. A classic image store and a containerd store may assign different engine identities to the same runnable configuration.

## Recovery

Build/export failures leave no remote publication. Later failures report attempted/completed package references, index publication, tag push, release creation, and asset uploads. The script preserves both archives, their checksums, and a credential-free `state.json` under a private `baikal-release-recovery-*` temporary directory and prints its path. Copy these files to durable storage if needed; normal system temporary-file cleanup can remove them. Authenticated client configuration and token headers are never retained there.

- **Platform push or index failure:** inspect staging references and digests. Published packages remain; do not overwrite a version or assume that a lost push response means nothing was published.
- **Index published, Git tag absent:** inspect the package/index and captured commit before completing the tag/release manually. Package-link failures also require checking the repository association.
- **Git push failure:** the local tag remains, and the remote may have received it. Check remote state before deleting a local-only tag or rerunning.
- **Release creation failure:** the remote tag remains; the release may already exist after a lost response. Inspect it before creating the missing release for that same tag.
- **Partial asset upload or verification failure:** inspect attachment names, sizes, commit, and digests. Use the retained files to upload only missing attachments through Forgejo's UI/API. Verify checksums first. Do not recreate the release, rewrite the tag, or replace already published assets automatically.

No publication step is automatically retried or rolled back. Replacing a version or matching assets occurs only after explicit re-release confirmation. Subprocess failures include bounded, redacted diagnostic context; API response bodies and credentials are not dumped into logs.

## Verification

Tests require OpenSSL and Docker CLI in addition to the release tools. Tests use disposable Git/HTTPS/OCI-shaped fixtures, fake Docker for orchestration, and real curl and Docker-client TLS inspection. They do not require daemon changes or publish production releases.

```sh
bash -n scripts/release.sh
python3 -m unittest discover -s tests
git diff --check
```

Real build verification must exercise both platforms, `sha256sum --check`, `docker load`, PHP extensions/autoloading, and an ephemeral Apache admin request without production bind mounts. Live publication verification needs a disposable Forgejo project/package namespace or an explicitly authorized new project version, package/release permissions, and valid client/daemon CA trust. Record classic-store or daemon negative-TLS checks as unavailable if the required separate environment is not provided.
