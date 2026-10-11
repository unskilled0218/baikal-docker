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
