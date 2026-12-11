# Build and release

- [Build and release](#build-and-release)
  - [Maintainer workflow](#maintainer-workflow)
  - [Pull a package](#pull-a-package)
  - [More detail](#more-detail)

## Maintainer workflow

Version 0.5.0 updates the bundled Baïkal application to 0.13.1 while retaining committed-input identity, default [package association](package-association.md), and Docker adapter verification. Read [configuration and trust](release-configuration.md) and [publication/recovery](release-publication.md) before running it. Update root `VERSION`, the settings' notes path, and committed versioned notes together. Run checks and push a clean `main` separately.

```sh
./scripts/release.sh --validate
./scripts/release.sh
```

The second command publishes real Git/image/release changes. It builds one AMD64/ARM64 image from committed source, ensures its configured repository association before Git tag publication, records immutable identity in an annotated version tag, promotes that digest to `latest`, and creates a notes-only release. An already-correct association is unchanged; a foreign association stops publication. It does not publish archives, create versioned registry aliases, deploy Baïkal, or repair ambiguous partial states.

## Pull a package

For private images, use a package-read token and the intended account:

```sh
cat "$HOME/.config/git/token" | docker login git.lan --username <your-login> --password-stdin
docker pull git.lan/dev/baikal-docker@sha256:<published-digest>
```

The index selects the host architecture automatically; add `--platform linux/arm64` to select ARM64 explicitly. Obtain the digest from the verified publication summary or annotated version tag. After a backup, explicitly update the Compose image to this digest, then pull and restart as described in [operations](operations.md#updates). `latest` is mutable and not an immutable deployment pin. The current Compose default deliberately remains the existing `v0.2.0` image.

## More detail

- [Configuration](release-configuration.md): settings, token migration, native plugin discovery, tools, and supported transport boundaries.
- [Publication and recovery](release-publication.md): sequence, retry states, upstream pin, limitations, and local changes.
- [Package association](package-association.md): default linking, no-write verification, foreign-association refusal, and uncertain outcomes.
- [Verification](verification.md): checks, safeguard migration map, and evidence boundaries.
- [Legacy archives](legacy-releases.md): load instructions for existing historical attachments only.
