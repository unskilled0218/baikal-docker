# goal

## command

- support image build with arm64
- push images to git repo
  - tar.gz, tar.gz.sha256 to releases
  - image to packages

## goal

Extend this project's release workflow to build and publish Baïkal images for `linux/arm64` while retaining `linux/amd64` support. Build both architectures from the same captured Git commit using the existing Dockerfile and the Baïkal version and SHA-256 arguments in `docker-compose.yml`.

Publish the images to the connected project's Forgejo Packages container registry under a versioned image reference. Provide a multi-platform reference that lets Docker select the matching AMD64 or ARM64 image when pulled. Derive the Forgejo project identity from the effective `origin` push connection, consistent with the current release command.

Attach compressed, Docker-loadable image archives to the matching Forgejo release as `.tar.gz` files, with a corresponding `.tar.gz.sha256` checksum file for each archive. Make artifact names identify the project release version and architecture so users can select the correct download. Checksums must cover the exact compressed files uploaded and support verification with `sha256sum --check` before decompression and `docker load`.

Keep one documented release command responsible for building both architectures, publishing the container package, pushing the matching Git version tag, creating the Forgejo release, and uploading its image archives and checksums. Record the source commit, published image reference, registry digest, and supported architectures in the release information. The archives, package images, Git tag, and release must all identify the same built source and project version.

Keep HTTPS verification enabled for Forgejo API, asset uploads, and container-registry operations. Support system CA trust or the existing `FORGEJO_CA_CERT` `.crt` input where applicable. Document any separate Docker daemon or builder CA-trust setup required for registry access. Keep credentials out of tracked files, normal logs, and command arguments, retaining the documented token-file invocation.

Stop on build, export, checksum, authentication, package publication, tag push, release creation, or asset upload failures. A failed build must not publish a Git tag, release, assets, or package. Report completed publication stages and recovery actions when later steps fail, without automatically deleting published artifacts or overwriting an existing version. Do not claim atomic publication across Git, Forgejo releases, and the registry.

Document prerequisites for native or emulated ARM64 builds, required Forgejo package and release permissions, registry login, custom CA trust, image pull commands, archive checksum verification, archive loading, and recovery from partial publication. Keep README concise and place detailed instructions under `docs/`.

## completion criteria

- The release workflow builds `linux/amd64` and `linux/arm64` images from one captured committed source snapshot, preserving existing Baïkal archive checksum verification.
- A versioned image is available through Forgejo Packages, and its published platform metadata includes both AMD64 and ARM64.
- The matching Forgejo release provides architecture-identifiable `.tar.gz` image archives and `.tar.gz.sha256` checksum files for download.
- Downloaded archives pass their checksum checks, load successfully into Docker, and identify the advertised image version and architecture.
- Published package digest, architecture metadata, release assets, and Git tag are tied to the captured commit and project release version.
- Verified TLS and credential protection cover the new registry and release-asset publication paths.
- Failure verification covers builds, exports, checksums, registry authentication/push, Git publication, and release-asset upload, including clear reporting of partial publication.
- Real verification builds both architectures, inspects the registry's platform metadata, and checks downloaded assets. Run architecture-appropriate PHP/application checks natively or under supported emulation; record unavailable checks and their prerequisites accurately.
- The existing local Compose startup remains usable, and the documentation explains how to use the published image or a downloaded archive.

## current context

The project is on `main`. Task `1-build-and-release` is archived under `tasks/_archives/`. `scripts/release.sh` delegates to `scripts/release.py`, which currently builds a single local image from a Git archive, captures its immutable image ID, pushes an annotated version tag, and creates a Forgejo release. It does not push container packages or upload release assets.

The connected remote is `ssh://git@git.lan/dev/baikal-docker.git`. The release command derives `https://git.lan` and `dev/baikal-docker` from that connection. Project version `0.1.0` is recorded in `VERSION`, and release `v0.1.0` has already been published. New publication must use a new project release version rather than replace that release.

The existing Dockerfile uses `debian:bookworm-slim` and `php:8.4-apache-bookworm`, with no architecture pin. Compose supplies Baïkal `0.12.1`, its upstream archive checksum, and local image reference `baikal-local:0.12.1`. The real AMD64 build and existing release flow have passed. ARM64 builds, registry publication, and downloadable image artifacts have not been verified. Docker Engine, Compose v2, and Buildx are available; ARM64 execution support and Forgejo registry availability/permissions still need inspection.

This document defines a fresh task goal. Implementation design, dependency setup, version changes, and code changes belong to later planning and implementation stages.
