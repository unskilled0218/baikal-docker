# Baïkal with Docker Compose

Runs [Baïkal](https://sabre.io/baikal/) **0.12.1** with Apache, PHP 8.4,
and SQLite. The image is built locally from the official upstream release
archive (including its dependencies), with SHA-256 verification. It does not
depend on `ckulka/baikal-docker`.

## Start

Install Docker Engine and the Docker Compose v2 plugin, then run from this directory:

```sh
docker compose up -d --build
docker compose ps
```

Open **http://<docker-host-ip>:8080/admin/** and complete the setup wizard.
If your browser runs on the Docker host, use **http://localhost:8080/admin/**.

1. Set your administrator password and timezone.
2. Select **SQLite** and keep the default database path under `Specific/db/`.
3. Sign in to the admin interface and create your calendar/contact users.

Use **http://<docker-host-ip>:8080/dav.php/** as your clients' CalDAV/CardDAV
server URL, with the credentials of a user created in the admin interface.
Replace `<docker-host-ip>` with the Docker host's IP address or hostname.
The `/.well-known/caldav` and `/.well-known/carddav` discovery URLs redirect
to `/dav.php`.

## Network configuration

The service listens on all host interfaces (`0.0.0.0`) on port
**8080**, making it available on your LAN.

For access over the Internet, put an HTTPS reverse proxy in front of the service.
The proxy must preserve the original `Host` and `Authorization` headers and
allow DAV methods such as `PROPFIND`, `REPORT`, `PUT`, and `DELETE`.

## Storage and backups

Two local folders beside `docker-compose.yml` are bind-mounted into the container
and persist across container rebuilds and replacements:

- `config/`: application configuration (`/var/www/baikal/config`).
- `data/`: SQLite database and other persistent data (`/var/www/baikal/Specific`).

Docker Compose creates these folders if they are missing. On startup, the
container creates `data/db/` and sets both folders' ownership to `www-data`
so Baïkal can write its configuration and database.

If you previously ran the named-volume setup, stop the old container and copy
the contents of its `baikal_config` and `baikal_data` volumes into `config/`
and `data/`, respectively, before starting this setup with existing data.

Only Baïkal's `html` directory is served by Apache; configuration and database
files are outside the document root.

For a consistent backup, stop the service while archiving both folders:

```sh
docker compose stop baikal
docker compose run --rm --no-deps --entrypoint tar baikal \
  -czf - -C /var/www/baikal config Specific > baikal-backup.tar.gz
docker compose start baikal
```

Both `docker compose down` and `docker compose down -v` leave these local
folders intact. Deleting `config/` or `data/` removes the stored configuration
or calendar/contact data.

## Updates

To pick up PHP/Apache base-image updates:

```sh
docker compose build --pull
docker compose up -d
```

To upgrade Baïkal, back up first, then update `BAIKAL_VERSION`,
`BAIKAL_SHA256`, and the local image tag in `docker-compose.yml` using the
version and release-asset digest from the
[official releases](https://github.com/sabre-io/Baikal/releases).
Rebuild with the commands above, then open `/admin/` and complete any
database migration requested by Baïkal. Updates are explicit rather than automatic.

## Logs and status

```sh
docker compose logs -f baikal
docker compose ps
```

The health check requests the admin endpoint and accepts the setup/login
redirect before initialization. It checks HTTP availability, not a full DAV sync.

## Build and release

The Docker project's version is recorded in `VERSION` using semantic versioning.
Release tags use `vMAJOR.MINOR.PATCH`, optionally with a prerelease suffix such as
`v0.1.0-rc.1`. This version need not match the bundled Baïkal version. Commit the
version change before releasing; the command requires a clean worktree, including
untracked files. Ignored persistent data is excluded.

Install Bash, Git, curl, Python 3, tar, Docker Engine, and the Docker Compose v2
plugin. Configure access to the Docker daemon and Git tag-push permissions.
Configure Git's author identity for annotated tags. The command builds committed
source without starting the service or uploading an image to a registry. The
image retains the configured Compose reference (`baikal-local:0.12.1`).

Create a Forgejo token with permission to read the repository and create releases.
Token scope names depend on your installed Forgejo version. Store the token in `$HOME/.config/forgejo/forgejo-token`.

For a custom Forgejo CA, choose either system trust or an explicit certificate file:

- **Install the CA in the environment running the release command.** On Debian/Ubuntu, with `ca-certificates` installed, run the following with administrator permissions, then omit `FORGEJO_CA_CERT`:

  ```sh
  cp /path/to/forgejo-ca.crt /usr/local/share/ca-certificates/forgejo-ca.crt
  update-ca-certificates
  ```

- **Use `FORGEJO_CA_CERT`.** Make the PEM-encoded `.crt` CA certificate or bundle available in that environment and set its path:

  ```bash
  export FORGEJO_CA_CERT='/path/to/forgejo-ca.crt'
  ```

If the release command runs inside a container, installing the CA on the host alone does not update the container's trust store. Install it inside the container, or mount the `.crt` into the container and use its container path for `FORGEJO_CA_CERT`. Omit the variable when system trust already validates Forgejo's certificate.

Release in Bash:

```bash
export FORGEJO_TOKEN="$(<"$HOME/.config/forgejo/forgejo-token")"
./scripts/release.sh v0.1.0
unset FORGEJO_TOKEN
```

The CA must trust the server certificate, and the certificate hostname must match the connected Git remote's hostname. HTTPS
verification stays enabled. The Forgejo address and owner/repository are derived
from the effective `origin` push URL; no separate URL or repository settings are needed.
For this project, `ssh://git@git.lan/dev/baikal-docker.git` selects
`https://git.lan` and `dev/baikal-docker`. SSH uses HTTPS port 443 for the API,
independently of the SSH port. HTTPS remotes preserve their port and any base path
before `owner/repository`. Local filesystem and other remote transports are rejected.
SSH keys and SSH host-key trust for `origin` are separate from HTTPS trust.
The effective origin push URL must match the API-advertised clone URL; multiple
push destinations and SSH host aliases with different hostnames are rejected.

The script builds an archive of one captured commit, records its immutable image
ID, pushes only an annotated version tag, then creates and verifies the Forgejo
release. The local image alias remains mutable; the recorded image ID identifies
this build. It uses a frozen Compose configuration and excludes ambient Compose
and interpolation variables and Forgejo credentials from Docker children.
Docker connection/client settings (`DOCKER_*`, `BUILDKIT_*`, `HOME`,
`XDG_CONFIG_HOME`, `SSH_AUTH_SOCK`), executable lookup, and proxy settings remain
available. The token is supplied to curl through a private temporary header file.

### Recovery

After a failed push, the local tag remains. Inspect the remote tag first; only
delete the local tag and rerun if remote publication did not occur.
After a pushed tag and failed release creation, inspect the tag and Forgejo
release, then create the missing release for that same tag through Forgejo's UI
or API. A lost POST response can mean the release already exists; check before
retrying. The command does not retry POST or delete published tags automatically.

Post-creation verification can fail with a release already published. Inspect
the release and remote tag's resolved commit before further action. Do not
recreate the release or rewrite the tag automatically.

### Verification

OpenSSL is a test-only dependency. Tests use disposable Git remotes, real curl,
a local HTTPS fixture, and fake Docker; they do not publish production releases.

```sh
bash -n scripts/release.sh
python3 -m unittest discover -s tests
git diff --check
docker compose build baikal
```

A live release check requires an explicitly supplied disposable Forgejo
repository, matching origin, valid HTTPS trust, a token, and a unique version tag.
