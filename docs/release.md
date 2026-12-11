# Build and release

- [Build and release](#build-and-release)
  - [Workflow](#workflow)
  - [Pull a package](#pull-a-package)
  - [More detail](#more-detail)

## Workflow

Version 0.6.0 adopts the schema-2 release process: publication generates release notes from commit subjects, pushes a preparation commit and then the next-minor `VERSION` bump to `main`. Only the maintainer changes the major version. Read [configuration and credentials](bash-configuration.md) and the [release checklist](release-process.md) before running it.

```sh
./scripts/release.sh --validate
./scripts/release.sh
```

Validation checks local settings, version, paths, and notes without credentials, Docker, state, or network access. No arguments publishes real Git/image/release changes: it builds or reuses both platforms, pushes the image, creates the notes-only release, verifies package association, and advances `VERSION`. It does not deploy Baïkal. A full clone and permission to push metadata to `main` are required.

The first schema-2 publication will write `docs/releases/<version>.md` and refuse a pre-existing file at that path. Review commit subjects before publication because they become public release notes. Older published tags keep the same annotation format and remain inspectable, but changed scripts do not adopt old publications.

## Pull a package

For private images, use a package-read token and the intended account. See [image usage](image-usage.md#authenticate-and-run) for login, pull, and immutable digest selection. The default Compose deployment stays on the existing `v0.2.0` image until an operator explicitly selects another tag or digest.

## More detail

- [Configuration and credentials](bash-configuration.md): settings, schema, token, tools, and Docker trust.
- [Release process](release-process.md): checklist, platform readiness, publication, recovery, and troubleshooting.
- [Publication and recovery](bash-publication.md): sequence, retry states, package association, and limits.
- [Platform preparation](platform-preparation.md): emulation installation and runtime checks.
- [Image usage](image-usage.md): authentication, platforms, and immutable references.
- [Verification](verification.md): local checks, coverage, and evidence boundaries.
