# Baïkal with Docker Compose

- [Baïkal with Docker Compose](#baïkal-with-docker-compose)
  - [Quick start](#quick-start)
  - [Documentation](#documentation)

Runs [Baïkal](https://sabre.io/baikal/) **0.12.1** with Apache, PHP 8.4, and SQLite. Version 0.4.0 links published packages to their configured repository by default; see [release notes](docs/releases/0.4.0.md). The default deployment still selects the existing AMD64/ARM64 `v0.2.0` image at `git.lan`; it is not silently upgraded.

## Quick start

Install Docker Engine and the Docker Compose v2 plugin. Configure Docker daemon trust for `git.lan` and [registry login](docs/release.md#pull-a-package) if the package is private. From the project directory:

```sh
docker compose pull baikal
docker compose up -d --no-build
docker compose ps
```

Open **http://<docker-host-ip>:8080/admin/**, or **http://localhost:8080/admin/** on the Docker host.

1. Set your administrator password and timezone.
2. Select SQLite and keep the database path under `Specific/db/`.
3. Sign in and create calendar/contact users.

Use **http://<docker-host-ip>:8080/dav.php/** for CalDAV/CardDAV clients with those users' credentials. The service listens on all host interfaces on port **8080**. Configuration and data persist in `config/` and `data/` beside the Compose file.

## Documentation

- [Operations](docs/operations.md): network configuration, storage, backups, updates, and logs.
- [Build and release](docs/release.md): AMD64/ARM64 image publication, package association, explicit digest upgrades, credentials, and recovery.
