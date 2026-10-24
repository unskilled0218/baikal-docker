# Legacy release archives

- [Legacy release archives](#legacy-release-archives)
  - [Load an existing archive](#load-an-existing-archive)

Only existing releases from the retired workflow provide image archives and `.sha256` attachments. New releases do not. The old publishing CLI, re-release prompts, and automatic package association are removed; old tags/releases and existing local `dist/` artifacts are not modified or migrated. Historical transaction tooling requires its original preserved checkout, not the current command.

## Load an existing archive

Download the matching architecture archive and checksum from an existing legacy release. For example:

```sh
sha256sum --check baikal-docker-v0.2.0-linux-arm64.tar.gz.sha256
gzip -dc baikal-docker-v0.2.0-linux-arm64.tar.gz | docker load
docker image inspect '<saved-reference-from-legacy-release>'
```

Check the restored reference's OS, architecture, revision, and version labels against the legacy release. The saved staging reference is the portable load handle, not the producer's engine ID. After backup and explicit deployment selection, retag locally only if required:

```sh
docker image tag '<saved-reference-from-legacy-release>' git.lan/dev/baikal-docker:v0.2.0
docker compose up -d --no-build --pull never
```

Never apply current-format retry or ownership rules to old publication records. Do not delete, rewrite, or re-release legacy content to make the new command accept it.
