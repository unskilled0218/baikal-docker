# goal

## command

- script build docker image then release git
- handle forgejo(self-host) with custom cert

## goal

Provide a script that builds this project's Docker image and, only after a successful build, pushes a version tag to `origin` (`ssh://git@git.lan/dev/baikal-docker.git`) and creates a release on the user's self-hosted Forgejo instance.

Use the existing Dockerfile and the Baïkal version, checksum, and image configuration in `docker-compose.yml`. Document the script's invocation, required tools, and release version input.

The release must reference the version tag for the commit used to build the image. Support a configurable Forgejo HTTPS base URL, API authentication token, and custom CA certificate bundle for the instance's certificate. Keep TLS certificate verification enabled and avoid storing authentication tokens in tracked files or printing them in logs. Document these settings and distinguish HTTPS certificate trust for the Forgejo API from SSH authentication for the Git remote.

The workflow must stop on build, Git, certificate validation, or Forgejo API failures, reject an existing release tag, and report the image, Git tag, and Forgejo release URL produced. A failed build must not publish a release. If the tag is pushed but Forgejo release creation fails, report that partial state and document recovery.

## completion criteria

- One documented script command builds the Docker image before pushing its Git release tag and creating its Forgejo release.
- The release tag identifies the committed source used for the image build.
- Forgejo API requests support the self-hosted HTTPS endpoint and a user-provided CA certificate bundle without disabling TLS verification.
- Documentation explains Forgejo authentication, custom certificate configuration, and SSH access to the Git remote.
- Build failure prevents tag creation and publication.
- Required arguments, missing tools, existing tags, Git publication errors, certificate errors, and Forgejo API errors produce clear failures.
- Verification covers a successful build and Forgejo release using custom certificate trust, rejection of an untrusted certificate, and the failure path that prevents release after an unsuccessful build.

## current context

The project builds Baïkal 0.12.1 as `baikal-local:0.12.1` using Docker Compose. Git uses `main` and tracks `origin/main` on self-hosted Forgejo. The Forgejo instance uses a custom certificate. Its HTTPS base URL and CA certificate path have not been supplied. There is no release script.

This task document defines the goal only. Implementation belongs to the later planning and implementation steps.
