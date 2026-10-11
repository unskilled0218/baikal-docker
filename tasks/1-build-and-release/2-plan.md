# plan

## scope

Implement one command that builds the existing Baïkal image, pushes a version tag for the built commit, and creates a release through the self-hosted Forgejo API. Support custom CA trust with HTTPS verification enabled.

Add `scripts/release.sh`, focused release tests, and a release section in `README.md`. Use the existing Dockerfile and Compose build arguments as the source of truth. Keep the image local; the requested publication target is the Forgejo release.

## Implementation Plan

### 1. Define the command and validate inputs

- Provide `./scripts/release.sh <tag>` with Bash strict error handling and a help option. Resolve the repository from the script location so invocation works outside the project directory.
- Require `FORGEJO_URL` and `FORGEJO_TOKEN`. Accept optional `FORGEJO_CA_CERT` pointing to a readable PEM CA bundle; otherwise use system trust. Accept optional `FORGEJO_REPOSITORY`, defaulting to `dev/baikal-docker`, with an explicit `owner/repository` format.
- Require Bash, Git, curl, Python 3, tar, Docker Engine access, and the Docker Compose v2 plugin. Use Python's standard library for JSON encoding and parsing rather than adding jq.
- Validate the tag with Git and restrict it to a documented version-tag format such as `v1.0.0` with optional prerelease suffixes. Require an HTTPS Forgejo base URL without embedded credentials, query, or fragment. Preserve a configured base path when constructing `/api/v1` URLs.
- Reject empty tokens and embedded newline characters before constructing authentication headers. Disable shell tracing before reading secrets. Do not log the token or put it directly in command arguments.
- Require a clean tracked and untracked worktree, excluding already ignored persistent data. Capture `HEAD` once as the release commit. Check that `origin` exists and that the selected tag does not exist locally or remotely; treat remote lookup failures as failures.

### 2. Add a Forgejo API helper with certificate trust

- Use curl with HTTPS-only protocol restrictions, normal hostname verification, bounded connection/request timeouts, and `--cacert` when `FORGEJO_CA_CERT` is set. Do not use insecure TLS options or follow redirects with the authentication header.
- Supply `Authorization: token ...` through a private temporary header file rather than the process argument list. Create temporary files with restrictive permissions and remove them on normal exit, failure, or interruption.
- Separate curl transport failures from HTTP status failures. Capture response bodies privately and parse expected JSON fields without dumping request headers or arbitrary server responses into logs.
- Before building, authenticate against `GET /api/v1/repos/{owner}/{repo}` and check `GET /api/v1/repos/{owner}/{repo}/releases/tags/{tag}`. Accept only the expected not-found status for an absent release; reject authentication, authorization, certificate, and other errors.
- Use `POST /api/v1/repos/{owner}/{repo}/releases` with JSON fields `tag_name`, `target_commitish`, `name`, `body`, `draft: false`, and `prerelease` derived from the documented tag format. Include the built commit, image reference, and image ID in the release body. Require HTTP 201 and a valid release URL before reporting success.

### 3. Build the captured source and publish in order

- Export the captured commit with `git archive` into a temporary build directory. Build from that snapshot so the image uses committed source even if the working tree changes during execution.
- Resolve the `baikal` service image and build configuration using `docker compose config --format json` from the snapshot with a controlled environment and no local `.env` loading. Validate that the service has an image reference and build configuration.
- Run `docker compose build baikal` against that snapshot. Preserve the existing `BAIKAL_VERSION`, `BAIKAL_SHA256`, Dockerfile, and image reference without duplicating their values in the script.
- Inspect and record the built image ID after the build. Stop before tag creation if the build or inspection fails.
- Create an annotated tag explicitly targeting the captured commit, then push only `refs/tags/<tag>` to `origin`. Do not push unrelated branches or tags. A concurrent remote tag creation must cause a normal push failure.
- Create the Forgejo release only after the tag push succeeds. On success, print the image reference, image ID, commit, tag, and Forgejo release URL.
- Track publication stages. If push fails, report that the local tag remains and that remote publication may need inspection. If release creation fails after the push, report that the remote tag remains and direct the user to the recovery procedure. Do not delete published tags automatically or automatically retry the release POST.

### 4. Document setup, invocation, and recovery

- Add required tools and Docker daemon access requirements to `README.md`. Document that the script builds an image without starting the service or uploading the image to a registry.
- Show invocation with `FORGEJO_URL`, `FORGEJO_REPOSITORY`, and `FORGEJO_CA_CERT` placeholders. Show a silent interactive token read and export instead of placing a real token in command history or tracked files.
- Explain that the certificate bundle must trust the Forgejo server certificate and that its hostname must match the HTTPS URL. Explain that `origin` uses SSH keys and SSH host-key trust separately from HTTPS certificate trust.
- Document Forgejo token permissions needed to read the repository and create releases. Note that token scope names depend on the installed Forgejo version.
- Explain that the release version identifies this Docker project and need not equal the bundled Baïkal version. State that the Compose image remains the configured local image reference.
- Document recovery after a pushed tag but failed release creation: inspect the tag and Forgejo release first, then create the missing release for that same tag through Forgejo's UI or API. If a POST response was lost, verify whether the release already exists before retrying. For a local-only tag after push failure, verify remote state before deleting the local tag and rerunning.

### 5. Verify orchestration, TLS, and the real build

- Add Python standard-library integration tests in `tests/test_release.py` using disposable Git repositories and a local bare remote. Run the actual script with a controlled fake Docker command and record build, tag-push, and API ordering.
- Run a local HTTPS Forgejo-shaped fixture using a temporary CA and a hostname-matching server certificate generated with OpenSSL. Use real curl to prove that the supplied CA permits access and that an untrusted certificate fails before publication.
- Cover the successful release payload and returned URL, build failure with no created tags or release POST, Git push failure with no release POST, existing local/remote tags, invalid or missing inputs, dirty source, unreadable CA bundle, authentication failure, and a failed release POST after a successful tag push.
- Assert that tags point to the captured commit, the build uses its exported source, and token values do not appear in captured output or curl argument records. Confirm that partial-publication errors identify the completed stage.
- Run `bash -n scripts/release.sh`, `python3 -m unittest discover -s tests`, and `git diff --check`.
- Once Docker Engine and Compose are available, run a real build using the configured Baïkal version and checksum. Exercise a live release only against an explicitly supplied disposable Forgejo repository with valid custom CA trust, credentials, and a unique test tag. Record unavailable integration checks rather than publishing test releases to the production repository.

## Acceptance Criteria

- One documented command builds committed source, pushes its version tag, and creates a matching Forgejo release in that order.
- The build retains the existing checksum verification and Compose image configuration.
- Custom CA trust works, and missing trust or hostname mismatch produces a verified TLS failure.
- Authentication tokens are absent from tracked files, normal output, and process arguments.
- Build failure leaves no new local tag, remote tag, or Forgejo release.
- Tag conflicts, push failures, and Forgejo failures stop the workflow with clear stage-specific errors.
- A failed release creation after tag publication reports the remote tag and documents safe recovery.
- Focused integration tests pass; real Docker and Forgejo checks are recorded with their actual outcomes or prerequisites.

## Risks And Decisions

- The Forgejo HTTPS base URL, CA bundle path, token, and installed Forgejo version are unknown. Keep connection settings configurable and confirm API compatibility during live verification.
- Docker and Compose are unavailable in the current agent container. The user must provide them and Docker daemon access for the real-build check; no system installation is part of this task.
- Creating the Git tag and Forgejo release is not atomic. Preserve completed publication stages and make recovery explicit.
- A lost POST response can leave an existing release despite an apparent failure. Inspect remote state before any retry.
- Building from a committed snapshot avoids tagging uncommitted source. The base images remain mutable under their existing tags, so the release records the resulting image ID without claiming reproducible image bytes.
- The tag is published independently of the current branch. Pushing the tag makes its captured commit reachable on the remote without pushing unrelated local commits through the branch.
