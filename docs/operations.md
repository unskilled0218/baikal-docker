# Operations

- [Operations](#operations)
  - [Network configuration](#network-configuration)
  - [Storage and backups](#storage-and-backups)
  - [Updates](#updates)
  - [Logs and status](#logs-and-status)

Run Compose commands from the project directory. See [quick start](../README.md) for initial setup.

## Network configuration

The service listens on all host interfaces (`0.0.0.0`) on port
**8080**, making it available on your LAN.

The `/.well-known/caldav` and `/.well-known/carddav` discovery URLs redirect to `/dav.php`.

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

To update the deployed image, explicitly select the desired immutable `git.l.an/dev/baikal-docker@sha256:<digest>` in `docker-compose.yml`, then pull and restart. Obtain the verified digest from the publication summary or the release's plain image tag. Git tags keep the `v` prefix; image tags do not. The existing default remains `v0.2.0`; do not replace it with mutable `latest` unless automatic alias movement is intended.

```sh
docker compose pull baikal
docker compose up -d --no-build
```

Back up before upgrading Baïkal. After deploying a newer image, open `/admin/` and complete any requested database migration. Updates are explicit rather than automatic.

For maintainers building a new release, update the `BAIKAL_VERSION` and `BAIKAL_SHA256` Dockerfile defaults using the version and release-asset digest from the [official releases](https://github.com/sabre-io/Baikal/releases). Build locally with `docker build --pull --tag baikal-local:check .`; do not overwrite the deployed version/digest alias with a development build. Follow [build and release](release.md) for publication. Root `VERSION` is the next project release to publish and is advanced automatically after publication; it is separate from the bundled Baïkal version. Release commands never start the application or mount production data.

## Logs and status

```sh
docker compose logs -f baikal
docker compose ps
```

The health check requests the admin endpoint and accepts the setup/login
redirect before initialization. It checks HTTP availability, not a full DAV sync.
