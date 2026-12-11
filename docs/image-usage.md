# Image usage

- [Image usage](#image-usage)
  - [Authenticate and run](#authenticate-and-run)
  - [Platforms and immutable references](#platforms-and-immutable-references)

## Authenticate and run

The image is `git.l.an/dev/baikal-docker`. Use your Gitea login and a protected package-read token. The example below uses login `dev`; replace it as needed. Never put tokens in arguments or logs.

```sh
docker login git.l.an --username dev --password-stdin < "$HOME/.config/token/git"
docker pull git.l.an/dev/baikal-docker:latest
```

The default deployment uses `git.l.an/dev/baikal-docker:v0.2.0` through Compose; see the [quick start](../README.md#quick-start). To deploy another release, explicitly select its plain version tag or verified digest in `docker-compose.yml`, then pull and restart as described in [operations](operations.md#updates). `latest` is mutable and not a deployment pin.

Publication verifies the package link to `dev/baikal-docker` for its Packages tab. The link covers all package versions; conflicting links are refused. See [association rules](bash-publication.md#package-association). No live publication or UI result is certified.

## Platforms and immutable references

Docker selects AMD64 or ARM64 automatically. Explicit runtime checks need a matching native daemon or approved emulation:

```sh
docker pull --platform linux/amd64 git.l.an/dev/baikal-docker:latest
docker pull --platform linux/arm64 git.l.an/dev/baikal-docker:latest
```

Select a specific release with its plain version tag (for example, `:0.6.0`); only Git tags have the `v` prefix. For reproducibility, replace mutable `:latest` with `@sha256:<verified-index-digest>` from verified registry/tag evidence. Runtime checks and live package inspection need separate approval. See [platform preparation](platform-preparation.md) and [publication limits](bash-publication.md#known-limits). Keep image instructions here, not in release notes.
