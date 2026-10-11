# goal

## command

- script build docker image then release git

## goal

Provide a script that builds this project's Docker image and, only after a successful build, publishes a Git release to `origin` (`ssh://git@git.lan/dev/baikal-docker.git`).

Use the existing Dockerfile and the Baïkal version, checksum, and image configuration in `docker-compose.yml`. Document the script's invocation, required tools, and release version input.

Treat a Git release as creating and pushing a version tag for the commit used to build the image. Confirm this interpretation during planning if a hosted release or Docker registry publication is required.

The workflow must stop on build or Git failures, reject an existing release tag, and report the image and Git tag produced. A failed build must not publish a release.

## completion criteria

- One documented script command builds the Docker image before publishing its Git release tag.
- The release tag identifies the committed source used for the image build.
- Build failure prevents tag creation and publication.
- Required arguments, missing tools, existing tags, and Git publication errors produce clear failures.
- Verification covers a successful build and release plus the failure path that prevents release after an unsuccessful build.

## current context

The project builds Baïkal 0.12.1 as `baikal-local:0.12.1` using Docker Compose. Git uses `main` and tracks `origin/main`. There is no release script or existing task directory.

This task document defines the goal only. Implementation belongs to the later planning and implementation steps.
