"""Build committed source and publish its tag and Forgejo release."""

import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from urllib.parse import quote, urlsplit


ROOT = Path(__file__).resolve().parent.parent
TAG_PATTERN = r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-[0-9A-Za-z]+(?:[.-][0-9A-Za-z]+)*)?"
HELP = """Usage: ./scripts/release.sh <tag>
Tag: vMAJOR.MINOR.PATCH, optionally followed by -prerelease (for example v1.0.0-rc.1).
Required: FORGEJO_TOKEN.
Optional: FORGEJO_CA_CERT (path to a PEM-encoded .crt CA certificate or bundle).
Forgejo HTTPS address and repository are derived from origin's push URL.
Builds a local image, pushes only the tag, and creates a Forgejo release.
"""


class ReleaseError(Exception):
  pass


def run(args, *, cwd=ROOT, env=None):
  result = subprocess.run(args, cwd=cwd, env=env, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True)
  if result.returncode:
    # Child output may include credentials or arbitrary server responses.
    raise ReleaseError(f"{args[0]} command failed (exit {result.returncode}).")
  return result.stdout.strip()


def docker_environment():
  # An allowlist also prevents ambient Compose interpolation inputs.
  names = {"PATH", "HOME", "USER", "LOGNAME", "TMPDIR", "XDG_CONFIG_HOME",
           "SSH_AUTH_SOCK", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY",
           "http_proxy", "https_proxy", "no_proxy"}
  return {key: value for key, value in os.environ.items()
          if key in names or key.startswith("DOCKER_") or key.startswith("BUILDKIT_")}


def destination(url):
  """Normalize explicit Git transports without resolving SSH host aliases."""
  if "://" not in url:
    match = re.fullmatch(r"(?:(?P<user>[^/@:]+)@)?(?P<host>[^/:]+):(?P<path>.+)", url)
    if match:
      return ("ssh", match["host"].lower(), match["user"] or "", 22,
              match["path"].rstrip("/").removesuffix(".git").lstrip("/"))
    local = Path(url).expanduser()
    return ("local", str((ROOT / local).resolve()))
  parsed = urlsplit(url)
  if parsed.scheme == "file" and parsed.netloc in ("", "localhost"):
    return ("local", str(Path(parsed.path).resolve()))
  if parsed.scheme not in ("ssh", "https", "http", "git") or not parsed.hostname:
    raise ReleaseError("Unsupported origin push transport.")
  if parsed.password or parsed.query or parsed.fragment:
    raise ReleaseError("Origin push URL must not contain passwords, queries, or fragments.")
  ports = {"ssh": 22, "https": 443, "http": 80, "git": 9418}
  return (parsed.scheme, parsed.hostname.lower(), parsed.username or "",
          parsed.port or ports[parsed.scheme],
          parsed.path.rstrip("/").removesuffix(".git").lstrip("/"))


def forgejo_connection(url):
  """Infer the HTTPS API and owner/repository from the connected Git remote."""
  identity = destination(url)
  if identity[0] not in ("ssh", "https") or any(c.isspace() for c in url):
    raise ReleaseError("Origin push URL must use SSH or HTTPS to identify Forgejo.")
  parts = identity[4].split("/")
  if len(parts) < 2 or any(not re.fullmatch(r"[A-Za-z0-9_.-]+", part)
                           or part in (".", "..") for part in parts):
    raise ReleaseError("Origin push URL must contain an owner/repository path.")
  host = identity[1]
  if ":" in host:
    host = "[" + host + "]"
  if identity[0] == "https" and identity[3] != 443:
    host += ":" + str(identity[3])
  base_path = "/" + "/".join(parts[:-2]) if len(parts) > 2 else ""
  return "https://" + host + base_path, "/".join(parts[-2:])


class Release:
  def __init__(self, tag, temp):
    self.tag = tag
    self.temp = Path(temp)
    self.stage = "preflight"
    self.image_run = None
    self.docker_env = docker_environment()

  def api(self, method, path, expected, payload=None):
    response = self.temp / "response.json"
    args = ["curl", "-q", "--silent", "--proto", "=https", "--proto-redir", "=https",
            "--connect-timeout", "10", "--max-time", "60", "--request", method,
            "--header", "@" + str(self.temp / "headers"),
            "--output", str(response), "--write-out", "%{http_code}"]
    if self.ca:
      args += ["--cacert", self.ca]
    if payload is not None:
      body = self.temp / "request.json"
      body.write_text(json.dumps(payload))
      args += ["--data-binary", "@" + str(body)]
    args += [self.base + path]
    try:
      status = run(args, env={k: v for k, v in os.environ.items()
                              if not k.startswith("FORGEJO_")})
    except ReleaseError:
      raise ReleaseError("Forgejo transport/TLS request failed.") from None
    if status not in expected:
      raise ReleaseError(f"Forgejo {method} request failed (HTTP {status}).")
    if status == "404":
      return None
    try:
      result = json.loads(response.read_text())
      if not isinstance(result, dict):
        raise ValueError()
      return result
    except (ValueError, OSError):
      raise ReleaseError("Forgejo returned an invalid JSON object.") from None

  def preflight(self):
    for tool in ("bash", "git", "curl", "python3", "tar", "docker"):
      if not shutil.which(tool):
        raise ReleaseError(f"Required tool missing: {tool}.")
    if not re.fullmatch(TAG_PATTERN, self.tag):
      raise ReleaseError("Invalid version tag; use vMAJOR.MINOR.PATCH[-prerelease].")
    run(["git", "check-ref-format", "refs/tags/" + self.tag])
    token = os.environ.get("FORGEJO_TOKEN", "")
    if not token.strip() or any(ord(c) < 32 or ord(c) == 127 for c in token):
      raise ReleaseError("FORGEJO_TOKEN must be nonempty and contain no control characters.")
    self.ca = os.environ.get("FORGEJO_CA_CERT", "")
    if self.ca:
      self.ca = str(Path(self.ca).resolve())
      if not Path(self.ca).is_file() or not os.access(self.ca, os.R_OK):
        raise ReleaseError("FORGEJO_CA_CERT must be a readable PEM CA bundle.")
    (self.temp / "headers").write_text("Authorization: token " + token + "\nContent-Type: application/json\n")
    if run(["git", "status", "--porcelain", "--untracked-files=all"]):
      raise ReleaseError("Release requires a clean tracked and untracked worktree.")
    self.commit = run(["git", "rev-parse", "HEAD"])
    urls = run(["git", "remote", "get-url", "--push", "--all", "origin"]).splitlines()
    if len(urls) != 1:
      raise ReleaseError("Origin must have exactly one effective push destination.")
    self.push_url = urls[0]
    identity = destination(self.push_url)
    url, repo = forgejo_connection(self.push_url)
    self.base = url + "/api/v1/repos/" + repo
    if run(["git", "tag", "--list", self.tag]):
      raise ReleaseError("Version tag already exists locally.")
    if run(["git", "ls-remote", "--tags", self.push_url, "refs/tags/" + self.tag]):
      raise ReleaseError("Version tag already exists remotely.")
    repository = self.api("GET", "", {"200"})
    advertised = repository.get("ssh_url" if identity[0] == "ssh" else "clone_url")
    if (repository.get("full_name") != repo or not isinstance(advertised, str)
        or destination(advertised) != identity):
      raise ReleaseError("Forgejo repository and origin push destination do not match.")
    if self.api("GET", "/releases/tags/" + quote(self.tag, safe=""), {"200", "404"}) is not None:
      raise ReleaseError("Forgejo release already exists.")
    run(["docker", "compose", "version"], env=self.docker_env)
    run(["docker", "info"], env=self.docker_env)

  def build(self):
    self.stage = "build"
    snapshot = self.temp / "source"
    snapshot.mkdir()
    archive = self.temp / "source.tar"
    run(["git", "archive", "--format=tar", "--output=" + str(archive), self.commit])
    run(["tar", "-xf", str(archive), "-C", str(snapshot)])
    config = json.loads(run(["docker", "compose", "--env-file", "/dev/null", "-f",
                            str(snapshot / "docker-compose.yml"), "config", "--format", "json"],
                           cwd=snapshot, env=self.docker_env))
    service = config.get("services", {}).get("baikal", {})
    self.image = service.get("image")
    if not isinstance(self.image, str) or not self.image or not service.get("build"):
      raise ReleaseError("Compose baikal service requires an image and build configuration.")
    self.image_run = "baikal-release:" + self.temp.name.lower()
    service["image"] = self.image_run
    frozen = snapshot / "release-compose.json"
    frozen.write_text(json.dumps(config))
    run(["docker", "compose", "--env-file", "/dev/null", "-f", str(frozen), "build", "baikal"],
        cwd=snapshot, env=self.docker_env)
    self.image_id = run(["docker", "image", "inspect", "--format", "{{.Id}}", self.image_run],
                        env=self.docker_env)
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", self.image_id):
      raise ReleaseError("Docker returned an invalid immutable image ID.")
    run(["docker", "image", "tag", self.image_id, self.image], env=self.docker_env)

  def publish(self):
    self.stage = "tag creation"
    run(["git", "tag", "-a", self.tag, self.commit, "-m", "Release " + self.tag])
    self.stage = "tag push"
    run(["git", "push", "--no-follow-tags", "--no-force", self.push_url,
         "refs/tags/" + self.tag + ":refs/tags/" + self.tag])
    self.stage = "release creation"
    result = self.api("POST", "/releases", {"201"}, {
      "tag_name": self.tag, "target_commitish": self.commit, "name": self.tag,
      "body": f"Commit: {self.commit}\nLocal image: {self.image}\nImage ID: {self.image_id}\n",
      "draft": False, "prerelease": "-" in self.tag,
    })
    self.stage = "published release verification"
    release_url = result.get("html_url", "")
    parsed = urlsplit(release_url)
    if (result.get("tag_name") != self.tag or parsed.scheme != "https" or not parsed.hostname
        or parsed.username is not None or parsed.password is not None
        or any(c.isspace() for c in release_url)):
      raise ReleaseError("Forgejo returned an unexpected release tag or invalid release URL.")
    remote_tag = self.api("GET", "/tags/" + quote(self.tag, safe=""), {"200"})
    if remote_tag.get("commit", {}).get("sha") != self.commit:
      raise ReleaseError("Published tag does not resolve to the built commit.")
    self.stage = "complete"
    print(f"Image: {self.image}\nImage ID: {self.image_id}\nCommit: {self.commit}\nTag: {self.tag}\nRelease: {release_url}")

  def failure(self, error):
    print(f"Release failed during {self.stage}: {error}", file=sys.stderr)
    if self.stage == "tag push":
      print("Local tag remains; remote publication may need inspection. Check remote state before deleting the local tag and rerunning.", file=sys.stderr)
    elif self.stage == "release creation":
      print("Remote tag remains; release may already exist. Inspect Forgejo before creating the missing release for the same tag. See docs/release.md recovery.", file=sys.stderr)
    elif self.stage == "published release verification":
      print("Release is already published. Inspect the release and remote tag commit; do not recreate the release or rewrite the tag automatically.", file=sys.stderr)

  def cleanup(self):
    if self.image_run:
      try:
        run(["docker", "image", "rm", self.image_run], env=self.docker_env)
      except (ReleaseError, OSError):
        print("Temporary image-reference cleanup failed; publication state is unchanged.", file=sys.stderr)


def main():
  if sys.argv[1:] in (["--help"], ["-h"]):
    print(HELP, end="")
    return 0
  if len(sys.argv) != 2:
    print(HELP, file=sys.stderr, end="")
    return 1
  os.umask(0o077)
  signal.signal(signal.SIGTERM, lambda *_: sys.exit(130))
  with tempfile.TemporaryDirectory(prefix="baikal-release-") as temp:
    release = Release(sys.argv[1], temp)
    try:
      release.preflight()
      release.build()
      release.publish()
      return 0
    except (ReleaseError, OSError, ValueError, TypeError, AttributeError) as error:
      release.failure(str(error) if isinstance(error, ReleaseError) else "Invalid configuration or tool response.")
      return 1
    except (KeyboardInterrupt, SystemExit):
      release.failure("Interrupted.")
      return 130
    finally:
      release.cleanup()


if __name__ == "__main__":
  sys.exit(main())
