# Build and release

Run commands from the project directory. See [quick start](../README.md) for running Baïkal.

## Requirements

Install Bash, Git, curl, Python 3, tar, Docker Engine, and the Docker Compose v2 plugin. Configure Docker daemon access, Git author identity, and permission to push tags to `origin`.

The Docker project's version is recorded in `VERSION` using semantic versioning. Release tags use `vMAJOR.MINOR.PATCH`, optionally with a prerelease suffix such as `v0.1.0-rc.1`. This version need not match the bundled Baïkal version. Commit the version change before releasing. The command requires a clean tracked and untracked worktree; ignored persistent data is excluded.

Create a Forgejo token with permission to read the repository and create releases. Token scope names depend on your Forgejo version. Store the token in `$HOME/.config/forgejo/forgejo-token`.

## CA trust

For a custom Forgejo CA, choose either system trust or an explicit certificate file. The `.crt` file must contain a PEM-encoded CA certificate or bundle that trusts the server certificate. The certificate hostname must match the connected Git remote's hostname. HTTPS verification stays enabled.

### Install the CA

Install the CA in the environment running the release command. On Debian/Ubuntu, with `ca-certificates` installed, run these commands with administrator permissions:

```sh
cp /path/to/forgejo-ca.crt /usr/local/share/ca-certificates/forgejo-ca.crt
update-ca-certificates
```

Omit `FORGEJO_CA_CERT` when system trust already validates Forgejo's certificate.

### Use FORGEJO_CA_CERT

Make the `.crt` available in the environment running the release command and set its path:

```bash
export FORGEJO_CA_CERT='/path/to/forgejo-ca.crt'
```

Installing the CA on a container's host does not update the container's trust store. Install it inside the container, or mount the `.crt` into the container and use its container path for `FORGEJO_CA_CERT`.

## Release

In Bash:

```bash
export FORGEJO_TOKEN="$(<"$HOME/.config/forgejo/forgejo-token")"
./scripts/release.sh v0.1.0
unset FORGEJO_TOKEN
```

The Forgejo address and owner/repository are derived from the effective `origin` push URL. For this project, `ssh://git@git.lan/dev/baikal-docker.git` selects `https://git.lan` and `dev/baikal-docker`. SSH remotes use HTTPS port 443 for the API, independently of the SSH port. HTTPS remotes preserve their port and any base path before `owner/repository`. Local filesystem and other remote transports are rejected.

SSH keys and SSH host-key trust are separate from HTTPS trust. The push URL must match the API-advertised clone URL. Multiple push destinations and SSH host aliases with different hostnames are rejected.

The command builds an archive of one captured commit, records its immutable image ID, pushes only its annotated version tag, then creates and verifies the Forgejo release. It does not start the service or upload an image to a registry. The image retains the configured Compose reference (`baikal-local:0.12.1`). The alias remains mutable; the recorded image ID identifies this build.

The build uses frozen Compose configuration and excludes ambient Compose variables, interpolation variables, and Forgejo credentials from Docker children. Docker connection/client settings (`DOCKER_*`, `BUILDKIT_*`, `HOME`, `XDG_CONFIG_HOME`, `SSH_AUTH_SOCK`), executable lookup, and proxy settings remain available. The token reaches curl through a private temporary header file.

## Recovery

After a failed push, the local tag remains. Inspect the remote tag first. Delete the local tag and rerun only if remote publication did not occur.

After a pushed tag and failed release creation, inspect both the tag and Forgejo release. Create a missing release for that same tag through Forgejo's UI or API. A lost POST response can mean the release already exists; check before retrying. The command does not retry POST or delete published tags automatically.

Post-creation verification can fail with a release already published. Inspect the release and remote tag's resolved commit before further action. Do not recreate the release or rewrite the tag automatically.

## Verification

OpenSSL is a test-only dependency. Tests use disposable Git remotes, real curl, a local HTTPS fixture, and fake Docker; they do not publish production releases.

```sh
bash -n scripts/release.sh
python3 -m unittest discover -s tests
git diff --check
docker compose build baikal
```

A live release check requires an explicitly supplied disposable Forgejo repository, matching origin, valid HTTPS trust, a token, and a unique version tag.
