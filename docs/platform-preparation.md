# Platform preparation

- [Platform preparation](#platform-preparation)
  - [Install AMD64 and ARM64 emulation](#install-amd64-and-arm64-emulation)
  - [Verify runtime support](#verify-runtime-support)

## Install AMD64 and ARM64 emulation

Before publication, confirm the Docker context, daemon host, builder nodes, and permission to change the host's kernel handlers. Prefer native nodes. When inspection succeeds but either required platform is missing, `scripts/release.sh` runs:

```sh
docker run --privileged --rm tonistiigi/binfmt --install amd64,arm64
docker buildx inspect --bootstrap
```

Installation runs once per invocation, before source verification and registry login. A failed inspection or unreadable platform list stops publication without triggering installation. If installation fails or the second inspection cannot confirm both platforms, publication stops before building. Check privileged container permissions and whether the builder uses a different host. `--validate` does not contact Docker.

The builder must advertise `linux/amd64` and `linux/arm64`. Prepare each builder/runtime host that needs emulation; one host's setup does not configure others. Recheck after restarts or environment changes.

## Verify runtime support

Advertising alone does not prove execution. With separate approval, run on the intended runtime context:

```sh
docker run --rm --platform linux/amd64 ubuntu:24.04 echo "Hello World"
docker run --rm --platform linux/arm64 ubuntu:24.04 echo "Hello World"
```

Both commands must exit zero and print `Hello World`; they may pull Ubuntu images. They check architecture execution, not this project's image or publication. See [image usage](image-usage.md) and [verification limits](verification.md).
