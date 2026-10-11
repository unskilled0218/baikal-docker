"""Build committed multiarchitecture images and publish Packages and release assets."""

import base64
import copy
import gzip
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import sys
import tarfile
import tempfile
import time
from urllib.parse import quote, urlsplit

if __package__:
  from .release_support import (CommandError, ReleaseError, SECRETS, digest_file,
                                json_metadata, run as execute, sanitized,
                                valid_digest, validate_archive)
else:
  from release_support import (CommandError, ReleaseError, SECRETS, digest_file,
                               json_metadata, run as execute, sanitized,
                               valid_digest, validate_archive)


ROOT = Path(__file__).resolve().parent.parent
ARCHITECTURES = ("amd64", "arm64")
TAG_PATTERN = r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-[0-9a-z]+(?:[.-][0-9a-z]+)*)?"
HELP = """Usage: ./scripts/release.sh [--build-only | --rerelease] <tag>
Tag: vMAJOR.MINOR.PATCH[-prerelease], lowercase (for example v0.2.0-rc.1).
Publishing requires FORGEJO_TOKEN. Optional: FORGEJO_CA_CERT (PEM-encoded .crt CA bundle).
Forgejo and registry identity come from origin's push URL.
Builds AMD64/ARM64, publishes Packages, pushes the tag, and uploads release archives/checksums.
Existing Git tags prompt before re-release in a terminal; the default is a local rebuild.
--rerelease also requests confirmation when stdin is redirected (answer y or yes).
--build-only builds locally without publishing, including when the tag is new.
Local build archives/checksums are saved under dist/<tag>/<run>/.
Docker Engine, Compose v2, Buildx, and both-platform execution are required.
"""


def run(args, **kwargs):
  kwargs.setdefault("cwd", ROOT)
  if args[0] == "git":
    env = dict(os.environ if kwargs.get("env") is None else kwargs["env"])
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE"):
      env.pop(key, None)
    kwargs["env"] = env
  return execute(args, **kwargs)


def docker_environment():
  names = {"PATH", "HOME", "USER", "LOGNAME", "TMPDIR", "XDG_CONFIG_HOME",
           "SSH_AUTH_SOCK", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY",
           "http_proxy", "https_proxy", "no_proxy"}
  return {key: value for key, value in os.environ.items()
          if key in names or key.startswith(("DOCKER_", "BUILDKIT_"))}


def destination(url):
  if "://" not in url:
    match = re.fullmatch(r"(?:(?P<user>[^/@:]+)@)?(?P<host>[^/:]+):(?P<path>.+)", url)
    if match:
      return ("ssh", match["host"].lower(), match["user"] or "", 22,
              match["path"].rstrip("/").removesuffix(".git").lstrip("/"))
    return ("local", str((ROOT / Path(url).expanduser()).resolve()))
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
  identity = destination(url)
  if identity[0] not in ("ssh", "https") or any(c.isspace() for c in url):
    raise ReleaseError("Origin push URL must use SSH or HTTPS to identify Forgejo.")
  parts = identity[4].split("/")
  if len(parts) < 2 or any(not re.fullmatch(r"[A-Za-z0-9_.-]+", part) or part in (".", "..") for part in parts):
    raise ReleaseError("Origin push URL must contain an owner/repository path.")
  host = "[" + identity[1] + "]" if ":" in identity[1] else identity[1]
  if identity[0] == "https" and identity[3] != 443:
    host += ":" + str(identity[3])
  base_path = "/" + "/".join(parts[:-2]) if len(parts) > 2 else ""
  return "https://" + host + base_path, "/".join(parts[-2:])


def https_url(url):
  if not isinstance(url, str) or any(secret and secret in url for secret in SECRETS):
    raise ReleaseError("Invalid or credential-bearing HTTPS URL in Forgejo response.")
  parsed = urlsplit(url)
  if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
      or parsed.password is not None or parsed.fragment or any(c.isspace() for c in url)):
    raise ReleaseError("Invalid HTTPS URL in Forgejo response.")
  parsed.port
  return parsed


def registry_security(info, authority, endpoint):
  config = info.get("RegistryConfig")
  if not isinstance(config, dict) or not isinstance(config.get("IndexConfigs"), dict) or not isinstance(config.get("InsecureRegistryCIDRs"), list):
    raise ReleaseError("Docker daemon registry security metadata is unavailable.")
  entry = config["IndexConfigs"].get(authority)
  if entry is not None and entry.get("Secure") is not True:
    raise ReleaseError("Target registry is configured as insecure on the Docker daemon.")
  host = urlsplit("https://" + authority).hostname
  try:
    addresses = {ipaddress.ip_address(item[4][0]) for item in socket.getaddrinfo(host, None)}
    networks = [ipaddress.ip_network(value) for value in config["InsecureRegistryCIDRs"]]
  except (OSError, ValueError):
    raise ReleaseError("Cannot establish the target registry's secure DNS/CIDR configuration.") from None
  if not addresses or any(address in network for address in addresses for network in networks):
    raise ReleaseError("Target registry resolves inside an insecure Docker registry CIDR.")
  if not endpoint.startswith("unix://") and entry is None:
    try:
      ipaddress.ip_address(host)
    except ValueError:
      raise ReleaseError("Remote daemon DNS/security boundary is unverifiable; configure an explicitly secure target registry.") from None


class Release:
  def __init__(self, tag, temp, *, build_only=False, rerelease=False):
    self.tag = tag
    self.temp = Path(temp)
    self.stage = "preflight"
    self.images = []
    self.assets = []
    self.progress = {"attempted_pushes": [], "pushed": [], "uploaded": []}
    self.publication_started = False
    self.docker_env = docker_environment()
    self.pub_env = None
    self.build_only = build_only
    self.explicit_build_only = build_only
    self.ask_rerelease = rerelease
    self.rerelease = False
    self.local_tag = False
    self.existing_release = None
    self.started = time.monotonic()

  def log(self, message):
    elapsed = time.monotonic() - self.started
    print(sanitized(f"[release +{elapsed:.0f}s] {message}"), file=sys.stderr, flush=True)

  def waiting(self):
    self.log("Still running: " + self.stage)

  def api(self, method, path, expected, payload=None, *, shape="object", upload=None, download=None):
    if path.startswith("https://"):
      parsed = https_url(path)
      origin = urlsplit(self.server)
      if (parsed.hostname, parsed.port or 443) != (origin.hostname, origin.port or 443):
        raise ReleaseError("Authenticated asset download must stay on the Forgejo HTTPS origin.")
      url = path
    else:
      url = self.server + path if path.startswith("/api/v1/") else self.base + path
    response = download or (self.temp / "response.json")
    args = ["curl", "-q", "--silent", "--proto", "=https", "--proto-redir", "=https",
            "--connect-timeout", "10", "--max-time", "1800" if upload or download else "60",
            "--speed-limit", "1", "--speed-time", "120", "--request", method,
            "--header", "@" + str(self.temp / "headers"), "--output", str(response),
            "--write-out", "%{http_code}"]
    if self.ca:
      args += ["--cacert", self.ca]
    if payload is not None:
      body = self.temp / "request.json"
      body.write_text(json.dumps(payload))
      args += ["--header", "Content-Type: application/json", "--data-binary", "@" + str(body)]
    if upload:
      escaped = str(upload).replace("\\", "\\\\").replace('"', '\\"')
      args += ["--form", 'attachment=@"' + escaped + '"']
    args += [url]
    endpoint = urlsplit(url).path
    self.log(f"Forgejo {method} {endpoint}")
    try:
      status = run(args, env={k: v for k, v in os.environ.items() if not k.startswith("FORGEJO_")},
                   progress=self.waiting)
    except CommandError as error:
      raise ReleaseError("Forgejo transport/TLS request failed: " + str(error)) from None
    self.log(f"Forgejo {method} {endpoint}: HTTP {status}")
    if status not in expected:
      endpoint = urlsplit(url).path
      hint = ""
      if status == "403":
        if path.startswith("/api/v1/packages/"):
          scope = "read:package" if method == "GET" else "write:package"
          hint = f" Check {scope} scope and package-owner access; repository-specific tokens cannot access Packages."
      raise ReleaseError(f"Forgejo {method} {endpoint} request failed (HTTP {status})." + hint)
    if status == "404":
      return None
    if download:
      return response
    if shape == "empty":
      if response.read_bytes().strip():
        raise ReleaseError("Forgejo empty-success response contained unexpected data.")
      return True
    result = json_metadata(response)
    expected_type = list if shape == "array" else dict
    if not isinstance(result, expected_type):
      raise ReleaseError("Forgejo returned an unexpected JSON response shape.")
    return result

  def preflight(self):
    self.log("Checking release prerequisites and clean source")
    if sys.version_info < (3, 11):
      raise ReleaseError("Python 3.11 or newer is required.")
    for tool in ("bash", "git", "curl", "python3", "tar", "docker"):
      if not shutil.which(tool):
        raise ReleaseError(f"Required tool missing: {tool}.")
    if not re.fullmatch(TAG_PATTERN, self.tag):
      raise ReleaseError("Invalid version tag; use lowercase vMAJOR.MINOR.PATCH[-prerelease].")
    run(["git", "check-ref-format", "refs/tags/" + self.tag])
    token = os.environ.get("FORGEJO_TOKEN", "")
    if token:
      SECRETS.add(token)
    if run(["git", "status", "--porcelain", "--untracked-files=all"]):
      raise ReleaseError("Release requires a clean tracked and untracked worktree.")
    local_tag = bool(run(["git", "tag", "--list", self.tag]))
    self.local_tag = local_tag
    self.commit = run(["git", "rev-parse", "refs/tags/" + self.tag + "^{commit}" if local_tag else "HEAD"])
    if local_tag:
      self.build_only = True
      self.log("Existing local tag " + self.tag + "; rebuilding its commit locally")
    urls = run(["git", "remote", "get-url", "--push", "--all", "origin"]).splitlines()
    if len(urls) != 1:
      raise ReleaseError("Origin must have exactly one effective push destination.")
    self.push_url = urls[0]
    identity = destination(self.push_url)
    self.check_git_rewrites(identity)
    self.server, self.repository = forgejo_connection(self.push_url)
    self.base = self.server + "/api/v1/repos/" + self.repository
    self.registry = urlsplit(self.server).netloc
    self.image = self.registry + "/" + self.repository.lower() + ":" + self.tag
    self.source_url = self.server + "/" + self.repository
    owner, name = self.repository.split("/")
    self.package_path = "/api/v1/packages/" + quote(owner, safe="") + "/container/" + quote(name.lower(), safe="")
    if not self.build_only:
      self.log("Checking remote Git tag " + self.tag)
      commit = self.remote_tag_commit()
      if commit:
        try:
          run(["git", "cat-file", "-e", commit + "^{commit}"])
        except CommandError:
          run(["git", "fetch", "--no-tags", "--no-write-fetch-head", self.push_url, "refs/tags/" + self.tag],
              capture=False, progress=self.waiting)
        self.commit = run(["git", "rev-parse", commit + "^{commit}"])
        self.build_only = True
        self.log("Existing remote tag " + self.tag + "; rebuilding its commit locally")
    self.log("Captured source commit " + self.commit)
    existing_tag = self.build_only and not self.explicit_build_only
    if self.ask_rerelease and not existing_tag:
      raise ReleaseError("--rerelease requires an existing Git version tag.")
    if existing_tag and (self.ask_rerelease or sys.stdin.isatty()):
      self.rerelease = self.confirm_rerelease()
      self.build_only = not self.rerelease
    if self.build_only:
      self.configure_builder()
      self.log("Local build preflight passed")
      return
    if self.rerelease:
      remote_commit = self.remote_tag_commit()
      if remote_commit and remote_commit != self.commit:
        raise ReleaseError("Local and remote version tags identify different commits; cannot re-release.")
    if not token.strip() or any(ord(c) < 32 or ord(c) == 127 for c in token):
      raise ReleaseError("FORGEJO_TOKEN must be nonempty and contain no control characters.")
    self.ca = os.environ.get("FORGEJO_CA_CERT", "")
    if self.ca:
      self.ca = str(Path(self.ca).resolve())
      if not Path(self.ca).is_file() or not os.access(self.ca, os.R_OK):
        raise ReleaseError("FORGEJO_CA_CERT must be a readable PEM CA bundle.")
    (self.temp / "headers").write_text("Authorization: token " + token + "\n")
    repository = self.api("GET", "", {"200"})
    advertised = repository.get("ssh_url" if identity[0] == "ssh" else "clone_url")
    if repository.get("full_name") != self.repository or not isinstance(advertised, str) or destination(advertised) != identity:
      raise ReleaseError("Forgejo repository and origin push destination do not match.")
    self.repo_id = repository.get("id")
    if type(self.repo_id) is not int or self.repo_id <= 0:
      raise ReleaseError("Forgejo repository ID is invalid.")
    self.existing_release = self.api("GET", "/releases/tags/" + quote(self.tag, safe=""), {"200", "404"})
    if self.existing_release is not None and not self.rerelease:
      raise ReleaseError("Forgejo release already exists.")
    if self.existing_release is not None and (self.existing_release.get("tag_name") != self.tag
        or type(self.existing_release.get("id")) is not int or self.existing_release["id"] <= 0):
      raise ReleaseError("Existing release identity is invalid.")
    try:
      login = run(["git", "config", "--get", "user.name"])
    except CommandError as error:
      if error.code != 1:
        raise
      login = ""
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", login):
      raise ReleaseError("Git user.name must be your Forgejo login username; configure git config user.name <username>.")
    SECRETS.add(base64.b64encode((login + ":" + token).encode()).decode())
    self.configure_docker(login, token)
    self.ensure_unused_version()
    self.check_package_association()
    self.log("Preflight passed")

  def confirm_rerelease(self):
    message = (f"Version {self.tag} exists at {self.commit}. Rebuild and re-release it? "
               "This replaces the package version and matching release assets. "
               "Answer no for a local rebuild only. [y/N]: ")
    print(sanitized(message), file=sys.stderr, end="", flush=True)
    answer = sys.stdin.readline().strip().lower()
    confirmed = answer in ("y", "yes")
    self.log("Re-release confirmed" if confirmed else "Local rebuild selected")
    return confirmed

  def remote_tag_commit(self):
    reference = "refs/tags/" + self.tag
    result = run(["git", "ls-remote", "--tags", self.push_url, reference, reference + "^{}"], progress=self.waiting)
    if not result:
      return None
    refs = dict((line.split()[1], line.split()[0]) for line in result.splitlines())
    commit = refs.get(reference + "^{}") or refs.get(reference)
    if not commit or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", commit):
      raise ReleaseError("Remote tag returned an invalid commit identity.")
    return commit

  def check_git_rewrites(self, identity):
    # get-url requires a locally configured remote; command-line -c alone is not sufficient.
    probe = Path(tempfile.mkdtemp(prefix="rewrite-probe-", dir=self.temp))
    run(["git", "init", "--bare", str(probe)], capture=False)
    try:
      rules = run(["git", "config", "--null", "--get-regexp", r"^url\..*\.(insteadof|pushinsteadof)$"])
    except CommandError as error:
      if error.code != 1:
        raise
      rules = ""
    with (probe / "config").open("a") as configuration:
      for record in rules.split("\0"):
        if record:
          key, value = record.split("\n", 1)
          rule = re.fullmatch(r"url\.(.*)\.(insteadof|pushinsteadof)", key)
          if not rule:
            raise ReleaseError("Invalid Git URL rewrite configuration.")
          # URL subsections may contain unrelated credentials; never put them in argv.
          configuration.write("\n[url " + json.dumps(rule[1], ensure_ascii=False) + "]\n")
          configuration.write("  " + rule[2] + " = " + json.dumps(value, ensure_ascii=False) + "\n")
    run(["git", "config", "--file", str(probe / "config"), "remote.probe.url", self.push_url])
    for options in ([], ["--push"]):
      second = run(["git", "remote", "get-url", *options, "--all", "probe"], cwd=probe).splitlines()
      if len(second) != 1 or destination(second[0]) != identity:
        raise ReleaseError("Captured origin push URL changes on a second Git rewrite resolution.")

  def configure_builder(self):
    self.log("Checking Docker and builder platforms")
    run(["docker", "compose", "version"], env=self.docker_env)
    run(["docker", "buildx", "version"], env=self.docker_env)
    builder = run(["docker", "buildx", "inspect"], env=self.docker_env)
    name = re.search(r"^Name:\s+(\S+)", builder, re.MULTILINE)
    platforms = re.findall(r"^Platforms:\s*(.+)$", builder, re.MULTILINE)
    supported = {value.strip() for line in platforms for value in line.split(",")}
    if not name or any("linux/" + arch not in supported for arch in ARCHITECTURES):
      raise ReleaseError("Selected Buildx builder requires AMD64 and ARM64 execution support.")
    self.builder = name[1]
    self.log("Selected builder " + self.builder + " for linux/amd64 and linux/arm64")
    info = json.loads(run(["docker", "info", "--format", "{{json .}}"], env=self.docker_env))
    self.native = {"x86_64": "amd64", "aarch64": "arm64"}.get(info.get("Architecture"), info.get("Architecture"))
    if self.native not in ARCHITECTURES:
      raise ReleaseError("Docker daemon native architecture must be AMD64 or ARM64.")
    self.docker_info = info

  def configure_docker(self, login, token):
    self.configure_builder()
    self.log("Checking registry TLS configuration")
    context = json.loads(run(["docker", "context", "inspect"], env=self.docker_env))
    if not isinstance(context, list) or len(context) != 1:
      raise ReleaseError("Cannot resolve the selected Docker context.")
    context = context[0]
    endpoint = self.docker_env.get("DOCKER_HOST") or context.get("Endpoints", {}).get("docker", {}).get("Host", "")
    registry_security(self.docker_info, self.registry, endpoint)
    config_dir = self.temp / "docker-auth"
    config_dir.mkdir()
    # A blank target entry makes ContainsAuth true, disabling Docker's automatic native-store discovery.
    (config_dir / "config.json").write_text(json.dumps({"auths": {self.registry: {}}, "currentContext": context["Name"]}))
    for key, group in (("MetadataPath", "meta"), ("TLSPath", "tls")):
      original = context.get("Storage", {}).get(key)
      if original and original != "<IN MEMORY>" and Path(original).is_dir():
        target = config_dir / "contexts" / group / Path(original).name
        shutil.copytree(original, target)
    self.pub_env = dict(self.docker_env, DOCKER_CONFIG=str(config_dir))
    if self.ca:
      self.pub_env["SSL_CERT_FILE"] = self.ca
    self.log("Logging into registry " + self.registry + " as " + login)
    run(["docker", "login", self.registry, "--username", login, "--password-stdin"],
        env=self.pub_env, input_text=token + "\n", capture=False, progress=self.waiting)
    self.log("Registry login passed")

  def inspect_registry(self, reference, *, absent=False, raw=False):
    args = ["docker", "buildx", "imagetools", "inspect"]
    args += ["--raw"] if raw else ["--format", "{{json .Manifest}}"]
    try:
      result = json.loads(run([*args, reference], env=self.pub_env, progress=self.waiting))
    except CommandError as error:
      diagnostic = error.diagnostic.lower()
      if absent and ("manifest unknown" in diagnostic or "no such manifest" in diagnostic
                     or reference.lower() + ": not found" in diagnostic):
        return None
      raise
    if not isinstance(result, dict):
      raise ReleaseError("Registry inspection returned invalid manifest metadata.")
    return result

  def ensure_unused_version(self):
    if self.rerelease:
      self.log("Confirmed replacement of container version " + self.image)
      return
    self.log("Checking container version " + self.image)
    if self.inspect_registry(self.image, absent=True) is not None:
      raise ReleaseError("Container image version already exists.")

  def check_package_association(self, *, required=False):
    # Forgejo package search is paginated; exact names are checked on every page.
    owner = self.repository.split("/")[0]
    page = 1
    found = False
    while True:
      packages = self.api("GET", "/api/v1/packages/" + quote(owner, safe="") +
                          f"?type=container&page={page}&limit=50", {"200"}, shape="array")
      for package in packages:
        if package.get("type") != "container" or package.get("name", "").lower() != self.repository.split("/")[1].lower():
          continue
        linked = package.get("repository")
        if linked and linked.get("id") != self.repo_id:
          raise ReleaseError("Container package is linked to another repository.")
        found = found or bool(linked)
      if len(packages) < 50:
        break
      page += 1
      if page > 1000:
        raise ReleaseError("Package listing pagination exceeded its bound.")
    if required and not found:
      self.api("POST", self.package_path + "/-/link/" + quote(self.repository.split("/")[1], safe=""),
               {"201"}, shape="empty")
      if not self.check_package_association():
        raise ReleaseError("Container package association verification failed.")
    return found

  def build(self):
    self.stage = "build"
    self.log("Exporting committed source and resolving Compose configuration")
    snapshot = self.temp / "source"
    snapshot.mkdir()
    archive = self.temp / "source.tar"
    run(["git", "archive", "--format=tar", "--output=" + str(archive), self.commit])
    run(["tar", "-xf", str(archive), "-C", str(snapshot)])
    config = json.loads(run(["docker", "compose", "--env-file", "/dev/null", "-f",
                            str(snapshot / "docker-compose.yml"), "config", "--format", "json"],
                           cwd=snapshot, env=self.docker_env))
    service = config.get("services", {}).get("baikal", {})
    self.local_image = service.get("image")
    if not isinstance(self.local_image, str) or not self.local_image or not isinstance(service.get("build"), dict):
      raise ReleaseError("Compose baikal service requires an image and build configuration.")
    context = Path(service["build"].get("context", ""))
    if not context.resolve().is_relative_to(snapshot):
      raise ReleaseError("Compose build context must stay within the captured source.")
    self.labels = {"org.opencontainers.image.source": self.source_url,
                   "org.opencontainers.image.revision": self.commit,
                   "org.opencontainers.image.version": self.tag}
    for arch in ARCHITECTURES:
      self.stage = "build " + arch
      self.log("Building linux/" + arch)
      reference = self.image + "-" + arch + "-" + self.temp.name.lower()
      image = {"architecture": arch, "reference": reference}
      self.images.append(image)
      frozen = copy.deepcopy(config)
      target = frozen["services"]["baikal"]
      target["image"] = reference
      target["platform"] = "linux/" + arch
      target["build"]["platforms"] = ["linux/" + arch]
      labels = target["build"].get("labels", {})
      if isinstance(labels, list):
        labels = dict(value.split("=", 1) for value in labels)
      target["build"]["labels"] = {**labels, **self.labels}
      compose = snapshot / ("release-" + arch + ".json")
      compose.write_text(json.dumps(frozen))
      run(["docker", "compose", "--env-file", "/dev/null", "-f", str(compose),
           "build", "--builder", self.builder, "baikal"], cwd=snapshot, env=self.docker_env,
          capture=False, progress=self.waiting)
      inspected = self.inspect_local(reference)
      image["engine_id"] = valid_digest(inspected["Id"])
      if inspected.get("Os") != "linux" or inspected.get("Architecture") != arch or any(
          inspected.get("Config", {}).get("Labels", {}).get(key) != value for key, value in self.labels.items()):
        raise ReleaseError("Built image platform or provenance does not match captured source.")
      self.log("Built and verified linux/" + arch + ": " + image["engine_id"])
    self.stage = "local alias"
    native = next(image for image in self.images if image["architecture"] == self.native)
    run(["docker", "image", "tag", native["engine_id"], self.local_image], env=self.docker_env)
    self.log("Updated native local image alias " + self.local_image)

  def inspect_local(self, reference):
    return json.loads(run(["docker", "image", "inspect", "--format", "{{json .}}", reference], env=self.docker_env))

  def export(self):
    for image in self.images:
      self.stage = "export " + image["architecture"]
      self.log("Saving and validating linux/" + image["architecture"] + " image archive")
      tar = self.temp / (image["architecture"] + ".tar")
      run(["docker", "image", "save", "--output", str(tar), image["reference"]],
          env=self.docker_env, capture=False, progress=self.waiting)
      image["config_digest"] = validate_archive(tar, image["reference"], image["architecture"], self.labels)
      if self.inspect_local(image["reference"])["Id"] != image["engine_id"]:
        raise ReleaseError("Unique staging reference changed during archive export.")
      name = f"baikal-docker-{self.tag}-linux-{image['architecture']}.tar.gz"
      compressed = self.temp / name
      self.log("Compressing " + name)
      with tar.open("rb") as source, compressed.open("wb") as output:
        with gzip.GzipFile(filename="", mode="wb", fileobj=output, mtime=0) as target:
          shutil.copyfileobj(source, target, 1024 * 1024)
      tar.unlink()
      self.log("Computing and verifying checksum for " + name)
      digest = digest_file(compressed)
      checksum = self.temp / (name + ".sha256")
      checksum.write_text(digest + "  " + name + "\n")
      if digest_file(compressed) != digest:
        raise ReleaseError("Compressed archive checksum verification failed.")
      image.update(archive=name, sha256=digest, saved_reference=image["reference"])
      self.assets.extend([compressed, checksum])
      self.log(f"Archive ready: {name} ({compressed.stat().st_size / (1024 * 1024):.1f} MiB)")

  def publish_packages(self):
    repository = self.image.rsplit(":", 1)[0]
    for image in self.images:
      self.stage = "package push " + image["architecture"]
      self.log("Pushing linux/" + image["architecture"] + " package " + image["reference"])
      self.publication_started = True
      self.progress["attempted_pushes"].append(image["reference"])
      if self.inspect_local(image["reference"])["Id"] != image["engine_id"]:
        raise ReleaseError("Unique staging reference changed before package push.")
      run(["docker", "push", image["reference"]], env=self.pub_env, capture=False, progress=self.waiting)
      self.progress["pushed"].append(image["reference"])
      self.log("Package push completed; verifying runnable manifest and configuration")
      descriptor = self.inspect_registry(image["reference"])
      raw = self.inspect_registry(image["reference"], raw=True)
      if "manifests" in raw:
        runnable = []
        for item in raw["manifests"]:
          if item.get("annotations", {}).get("vnd.docker.reference.type") == "attestation-manifest":
            continue
          runnable.append(item)
        if len(runnable) != 1 or runnable[0].get("platform", {}).get("os") != "linux" or runnable[0].get("platform", {}).get("architecture") != image["architecture"]:
          raise ReleaseError("Staging index contains unexpected or ambiguous runnable platforms.")
        digest = valid_digest(runnable[0].get("digest"))
        raw = self.inspect_registry(repository + "@" + digest, raw=True)
      else:
        digest = valid_digest(descriptor.get("digest"))
      if raw.get("config", {}).get("digest") != image["config_digest"]:
        raise ReleaseError("Pushed image configuration digest does not match its saved archive.")
      image["manifest_digest"] = digest
      self.log("Verified linux/" + image["architecture"] + " manifest " + digest)
    self.stage = "package index publication"
    self.log("Creating and publishing AMD64/ARM64 index " + self.image)
    self.ensure_unused_version()
    children = [repository + "@" + image["manifest_digest"] for image in self.images]
    run(["docker", "manifest", "create", self.image, *children], env=self.pub_env, capture=False)
    for image, child in zip(self.images, children):
      run(["docker", "manifest", "annotate", self.image, child, "--os", "linux", "--arch", image["architecture"]],
          env=self.pub_env, capture=False)
    self.progress["index_attempted"] = True
    self.index_digest = valid_digest(run(["docker", "manifest", "push", "--purge", self.image],
                                        env=self.pub_env, progress=self.waiting))
    self.progress["index_digest"] = self.index_digest
    self.verify_index()
    self.log("Published and verified index " + self.index_digest)
    self.stage = "package association"
    self.log("Verifying repository package association")
    self.check_package_association(required=True)
    self.progress["associated"] = True

  def save_local_build(self):
    self.stage = "saving local build"
    directory = ROOT / "dist" / self.tag / self.temp.name
    self.log("Saving local build artifacts to " + str(directory))
    directory.mkdir(parents=True)
    for asset in self.assets:
      shutil.move(asset, directory / asset.name)
    (directory / "build.json").write_text(json.dumps({
      "tag": self.tag, "commit": self.commit, "local_image": self.local_image,
      "images": self.images,
    }, indent=2) + "\n")
    self.stage = "complete"
    self.log("Local rebuild completed; image references and archives retained")
    print(f"Local image: {self.local_image}\nCommit: {self.commit}\nTag: {self.tag}\nArtifacts: {directory}")
    for image in self.images:
      print("Local " + image["architecture"] + " image: " + image["reference"])

  def verify_index(self):
    descriptor = self.inspect_registry(self.image)
    raw = self.inspect_registry(self.image, raw=True)
    expected = {(image["architecture"], image["manifest_digest"]) for image in self.images}
    entries = raw.get("manifests", [])
    actual = {(item.get("platform", {}).get("architecture"), item.get("digest")) for item in entries}
    if descriptor.get("digest") != self.index_digest or len(entries) != 2 or actual != expected or any(
        item.get("platform", {}).get("os") != "linux" for item in entries):
      raise ReleaseError("Published index digest or platforms do not match captured builds.")

  def publish(self):
    self.stage = "tag destination recheck"
    self.log("Rechecking Git publication destination")
    self.check_git_rewrites(destination(self.push_url))
    remote_commit = self.remote_tag_commit() if self.rerelease else None
    if remote_commit and remote_commit != self.commit:
      raise ReleaseError("Remote tag changed during the build; cannot re-release.")
    if remote_commit:
      self.log("Reusing remote Git tag " + self.tag)
    else:
      self.stage = "tag creation"
      if self.local_tag:
        if run(["git", "rev-parse", "refs/tags/" + self.tag + "^{commit}"]) != self.commit:
          raise ReleaseError("Local tag changed during the build; cannot re-release.")
        self.log("Reusing local Git tag " + self.tag)
      else:
        self.log("Creating annotated Git tag " + self.tag)
        run(["git", "tag", "-a", self.tag, self.commit, "-m", "Release " + self.tag])
      self.progress["local_tag"] = True
      self.stage = "tag push"
      self.log("Pushing Git tag " + self.tag)
      self.progress["tag_push_attempted"] = True
      run(["git", "push", "--no-follow-tags", "--no-force", self.push_url,
           "refs/tags/" + self.tag + ":refs/tags/" + self.tag], capture=False, progress=self.waiting)
    self.progress["remote_tag"] = True
    self.stage = "release creation"
    self.log(("Updating" if self.existing_release else "Creating") + " Forgejo release " + self.tag)
    self.progress["release_attempted"] = True
    body = f"Commit: {self.commit}\nImage: {self.image}\nIndex digest: {self.index_digest}\nPlatforms: linux/amd64, linux/arm64\n"
    body += "\n" + json.dumps(self.images, indent=2)
    payload = {"name": self.tag, "body": body, "draft": False, "prerelease": "-" in self.tag}
    if self.existing_release:
      self.progress["release_id"] = self.existing_release["id"]
      result = self.api("PATCH", "/releases/" + str(self.existing_release["id"]), {"200"}, payload)
    else:
      payload.update(tag_name=self.tag, target_commitish=self.commit)
      result = self.api("POST", "/releases", {"201"}, payload)
    self.stage = "published release verification"
    self.release_url = result.get("html_url", "")
    https_url(self.release_url)
    self.release_id = result.get("id")
    if result.get("tag_name") != self.tag or type(self.release_id) is not int or self.release_id <= 0:
      raise ReleaseError("Forgejo returned an unexpected release tag or invalid ID.")
    if self.existing_release and self.release_id != self.existing_release["id"]:
      raise ReleaseError("Updated release ID does not match the existing release.")
    self.progress["release_id"] = self.release_id
    old_assets = self.api("GET", f"/releases/{self.release_id}/assets", {"200"}, shape="array") if self.existing_release else []
    attachments = []
    for asset in self.assets:
      self.stage = "asset upload " + asset.name
      for old in old_assets:
        if old.get("name") == asset.name:
          if type(old.get("id")) is not int or old["id"] <= 0:
            raise ReleaseError("Existing attachment identity is invalid.")
          self.log("Replacing existing release asset " + asset.name)
          self.progress["asset_delete_attempted"] = asset.name
          self.api("DELETE", f"/releases/{self.release_id}/assets/{old['id']}", {"204"}, shape="empty")
          self.progress.setdefault("deleted_assets", []).append(asset.name)
      self.log(f"Uploading {asset.name} ({asset.stat().st_size / (1024 * 1024):.1f} MiB)")
      self.progress["upload_attempted"] = asset.name
      attachment = self.api("POST", f"/releases/{self.release_id}/assets?name=" + quote(asset.name, safe=""),
                            {"201"}, upload=asset)
      if (type(attachment.get("id")) is not int or attachment["id"] <= 0
          or attachment.get("name") != asset.name or attachment.get("size") != asset.stat().st_size):
        raise ReleaseError("Forgejo returned invalid attachment identity or size.")
      https_url(attachment.get("browser_download_url", ""))
      attachments.append(attachment)
      self.progress["uploaded"].append(asset.name)
      self.log("Uploaded " + asset.name)
    self.stage = "published assets verification"
    self.log("Listing and downloading published assets for verification")
    listed = self.api("GET", f"/releases/{self.release_id}/assets", {"200"}, shape="array")
    verification = self.temp / "downloads"
    verification.mkdir()
    for asset, attachment in zip(self.assets, attachments):
      matches = [item for item in listed if item.get("name") == asset.name]
      if len(matches) != 1 or any(matches[0].get(key) != attachment[key] for key in ("id", "size")):
        raise ReleaseError("Published release assets are missing or have unexpected metadata.")
      downloaded = verification / asset.name
      self.log("Downloading and checking " + asset.name)
      self.api("GET", attachment["browser_download_url"], {"200"}, download=downloaded)
      if downloaded.stat().st_size != asset.stat().st_size or digest_file(downloaded) != digest_file(asset):
        raise ReleaseError("Downloaded release asset checksum does not match the local original.")
    for image in self.images:
      self.log("Validating downloaded linux/" + image["architecture"] + " archive")
      if validate_archive(verification / image["archive"], image["reference"], image["architecture"], self.labels) != image["config_digest"]:
        raise ReleaseError("Downloaded archive configuration digest differs from its build.")
    self.stage = "published release verification"
    self.log("Checking final Git commit, package index, and repository association")
    remote_tag = self.api("GET", "/tags/" + quote(self.tag, safe=""), {"200"})
    if remote_tag.get("commit", {}).get("sha") != self.commit:
      raise ReleaseError("Published tag does not resolve to the built commit.")
    self.verify_index()
    if not self.check_package_association():
      raise ReleaseError("Published package is no longer associated with the connected repository.")
    self.stage = "complete"
    self.log("Release completed successfully")
    print(f"Image: {self.image}\nIndex digest: {self.index_digest}\nPlatforms: linux/amd64, linux/arm64\nCommit: {self.commit}\nTag: {self.tag}\nRelease: {self.release_url}")
    for attachment in attachments:
      print("Asset: " + attachment["browser_download_url"])

  def failure(self, error):
    print(sanitized(f"Release failed during {self.stage}: {error}"), file=sys.stderr)
    if self.progress.get("tag_push_attempted") and not self.progress.get("remote_tag"):
      print("Local tag remains; remote publication may need inspection.", file=sys.stderr)
    if self.progress.get("remote_tag"):
      print("Remote tag remains; inspect the release and assets before retrying.", file=sys.stderr)
    if self.progress.get("release_attempted"):
      print("Release may already be published; do not recreate it or rewrite the tag automatically.", file=sys.stderr)
    if self.publication_started:
      recovery = Path(tempfile.mkdtemp(prefix="baikal-release-recovery-"))
      for asset in self.assets:
        if asset.is_file():
          shutil.move(asset, recovery / asset.name)
      summary = {"stage": self.stage, "commit": self.commit, "tag": self.tag, "image": self.image,
                 "images": self.images, "progress": self.progress}
      (recovery / "state.json").write_text(json.dumps(summary, indent=2) + "\n")
      print("Package publication was attempted; inspect remote state. Recovery files: " + str(recovery), file=sys.stderr)
    print("See docs/release.md recovery.", file=sys.stderr)

  def cleanup(self):
    if self.build_only and self.stage == "complete":
      return
    if self.images:
      self.log("Cleaning up temporary local image references")
    for image in self.images:
      try:
        run(["docker", "image", "rm", image["reference"]], env=self.docker_env, capture=False)
      except (ReleaseError, OSError):
        print("Temporary image-reference cleanup failed; publication state is unchanged.", file=sys.stderr)


def main():
  if sys.argv[1:] in (["--help"], ["-h"]):
    print(HELP, end="")
    return 0
  arguments = sys.argv[1:]
  build_only = bool(arguments and arguments[0] == "--build-only")
  rerelease = bool(arguments and arguments[0] == "--rerelease")
  if build_only or rerelease:
    arguments = arguments[1:]
  if len(arguments) != 1:
    print(HELP, file=sys.stderr, end="")
    return 1
  os.umask(0o077)
  signal.signal(signal.SIGTERM, lambda *_: sys.exit(130))
  with tempfile.TemporaryDirectory(prefix="baikal-release-") as temp:
    release = Release(arguments[0], temp, build_only=build_only, rerelease=rerelease)
    try:
      release.preflight()
      release.build()
      release.export()
      if release.build_only:
        release.save_local_build()
        return 0
      release.publish_packages()
      release.publish()
      return 0
    except (ReleaseError, OSError, ValueError, TypeError, AttributeError, KeyError, tarfile.TarError) as error:
      try:
        release.failure(str(error) if isinstance(error, ReleaseError) else "Invalid configuration, archive, or tool response.")
      except OSError:
        print("Recovery file preservation failed; inspect remote publication state before retrying.", file=sys.stderr)
      return 1
    except (KeyboardInterrupt, SystemExit):
      release.failure("Interrupted.")
      return 130
    finally:
      release.cleanup()


if __name__ == "__main__":
  sys.exit(main())
