#!/usr/bin/env python3
"""Standard-library data and I/O helpers for the Bash release sequence; no legacy imports."""

import base64
import fcntl
import hashlib
import ipaddress
import json
import os
from pathlib import Path, PurePosixPath
import re
import selectors
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tarfile
import time
from urllib.parse import quote, urlencode, urlsplit


API_LIMIT = 4194304
CONFIG_LIMIT = 1048576
ANNOTATION_LIMIT = 65536
REF_LIMIT = 16777216
INVENTORY_LIMIT = 67108864
PAGE_LIMIT = 1002
ITEM_LIMIT = 100000
READ_SECONDS = 60
MARKER = "container-release-bash/1\n"
PLATFORMS = ["linux/amd64", "linux/arm64"]
RELEASE_SCRIPTS = ("release.sh", "release-common.sh", "release-data.py")
RELEASE_INPUT_LIMITS = {
  "scripts/release.json": ANNOTATION_LIMIT,
  "VERSION": 128,
  **{"scripts/" + name: API_LIMIT for name in RELEASE_SCRIPTS},
}


class Refusal(Exception):
  pass


class CommandFailed(Refusal):
  pass


def require(value, message):
  if not value:
    raise Refusal(message)


def canonical(value):
  return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def sha(data):
  return "sha256:" + hashlib.sha256(data).hexdigest()


def unique(pairs):
  result = {}
  for key, value in pairs:
    require(key not in result, "Duplicate JSON field")
    result[key] = value
  return result


def decode(data):
  return json.loads(data.decode("utf-8"), object_pairs_hook=unique,
                    parse_constant=lambda _: (_ for _ in ()).throw(Refusal("Invalid JSON number")))


def read(path, limit=API_LIMIT):
  with Path(path).open("rb") as source:
    data = source.read(limit + 1)
  require(len(data) <= limit, "Input exceeds byte limit")
  return data


def document(path, limit=API_LIMIT):
  return decode(read(path, limit))


def write(path, value):
  Path(path).write_bytes(canonical(value) + b"\n")


def version(value):
  require(isinstance(value, str) and re.fullmatch(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", value),
          "Version must be MAJOR.MINOR.PATCH")
  return tuple(map(int, value.split(".")))


def digest(value):
  return isinstance(value, str) and re.fullmatch(r"sha256:[0-9a-f]{64}", value) is not None


def path_text(value):
  require(isinstance(value, str) and value and not PurePosixPath(value).is_absolute() and
          ".." not in PurePosixPath(value).parts and not re.search(r"[\x00-\x1f\x7f]", value), "Unsafe relative path")
  return value


def regular(root, name):
  path_text(name)
  path = Path(root) / name
  require(path.resolve().is_relative_to(Path(root).resolve()), "Path escapes project")
  require(all(not p.is_symlink() for p in [path, *path.parents] if p != Path(root).parent), "Symlink input refused")
  require(path.is_file(), "Required regular file is missing")
  return path


def reject_index_flags(root, names):
  records = git(root, "--literal-pathspecs", "ls-files", "-v", "-z", "--", *names).split(b"\x00")
  require(records.pop() == b"", "Incomplete release input index metadata")
  observed = {}
  for record in records:
    require(len(record) > 2 and record[1:2] == b" ", "Invalid release input index metadata")
    name = record[2:].decode("utf-8")
    require(name not in observed, "Duplicate release input index metadata")
    observed[name] = record[:1]
  require(set(observed) == set(names), "Release inputs must be indexed regular committed files")
  require(all(flag == b"H" for flag in observed.values()),
          "Protected release input index flags refused; remove assume-unchanged/skip-worktree explicitly")


def bind_inputs(root, commit, inputs, limits):
  """Index diagnostics are additional policy, never proof of the captured bytes."""
  reject_index_flags(root, list(inputs))
  for name, raw in inputs.items():
    require(raw == blob(root, commit, name, limits[name]), "Release input differs from captured commit: " + name)


def settings(root, commit=None):
  root = Path(root)
  inputs = {name: read(regular(root, name), limit) for name, limit in RELEASE_INPUT_LIMITS.items()}
  if commit is not None:
    bind_inputs(root, commit, inputs, RELEASE_INPUT_LIMITS)
  config = decode(inputs["scripts/release.json"])
  fields = {"schema", "gitea", "repository", "image", "username", "token_file", "notes", "platforms"}
  require(isinstance(config, dict) and set(config) == fields and type(config["schema"]) is int and config["schema"] == 1,
          "Invalid Bash release configuration")
  require(all(isinstance(config[k], str) and config[k] and not re.search(r"[\x00-\x1f\x7f]", config[k])
              for k in fields - {"schema", "platforms"}), "Invalid configuration string")
  origin = urlsplit(config["gitea"])
  require(origin.scheme == "https" and origin.hostname and not origin.username and not origin.password and
          origin.path in ("", "/") and not origin.query and not origin.fragment and
          re.fullmatch(r"https://[A-Za-z0-9.-]+(?::[0-9]+)?/?", config["gitea"]), "Expected credential-free HTTPS origin")
  name = r"[a-z0-9][a-z0-9._-]*"
  require(re.fullmatch(name + "/" + name, config["repository"]), "Invalid repository")
  owner = config["repository"].split("/")[0]
  require(re.fullmatch(re.escape(origin.netloc + "/" + owner + "/") + name, config["image"]), "Image scope differs")
  require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", config["username"]), "Invalid login")
  require(config["platforms"] == PLATFORMS, "Require linux/amd64 and linux/arm64 in that order")
  regular(root, "Dockerfile")
  regular(root, ".dockerignore")
  release_version = inputs["VERSION"].decode().strip()
  version(release_version)
  require(len(release_version) <= 16, "Version exceeds supported registry-tag length")
  notes_raw = read(regular(root, config["notes"]), ANNOTATION_LIMIT)
  if commit is not None:
    bind_inputs(root, commit, {config["notes"]: notes_raw}, {config["notes"]: ANNOTATION_LIMIT})
  local_notes = notes_raw.decode("utf-8")
  require(local_notes.startswith("# Release v" + release_version + "\n") and "\x00" not in local_notes,
          "Release notes heading differs from VERSION")
  script_hash = sha(b"".join(name.encode() + b"\x00" + inputs["scripts/" + name] for name in RELEASE_SCRIPTS))
  return config | {"gitea": config["gitea"].rstrip("/"), "version": release_version, "tag": "v" + release_version,
                   "config_hash": sha(inputs["scripts/release.json"]), "script_hash": script_hash}


def capture(arguments, limit=REF_LIMIT, seconds=READ_SECONDS, input_data=None, streams=None):
  """Drain bounded pipes concurrently; terminate the whole owned process group on failure."""
  extra = streams or {}
  pipes, readers, limits = {}, {}, {}
  for name, cap in extra.items():
    reader, writer = os.pipe()
    pipes[name] = (reader, writer)
    readers[name], limits[name] = reader, cap
  arguments = [str(a).replace("{body}", f"/dev/fd/{pipes['body'][1]}")
               .replace("{headers}", f"/dev/fd/{pipes['headers'][1]}") if pipes else str(a) for a in arguments]
  process = None
  selector = selectors.DefaultSelector()
  try:
    environment = {k: v for k, v in os.environ.items() if k not in
                   ("GIT_TOKEN", "GIT_USERNAME", "FORGEJO_TOKEN", "FORGEJO_USER", "GITEA_TOKEN", "GITEA_USERNAME")}
    process = subprocess.Popen(arguments, stdin=subprocess.PIPE if input_data is not None else subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
                               env=environment, pass_fds=tuple(w for _, w in pipes.values()))
    for _, writer in pipes.values():
      os.close(writer)
    readers |= {"stdout": process.stdout.fileno(), "stderr": process.stderr.fileno()}
    limits |= {"stdout": limit, "stderr": CONFIG_LIMIT}
    buffers = {name: bytearray() for name in readers}
    for name, reader in readers.items():
      os.set_blocking(reader, False)
      selector.register(reader, selectors.EVENT_READ, name)
    pending_input = memoryview(input_data or b"")
    if input_data is not None:
      os.set_blocking(process.stdin.fileno(), False)
      selector.register(process.stdin.fileno(), selectors.EVENT_WRITE, "stdin")
    deadline = time.monotonic() + seconds
    while selector.get_map():
      if time.monotonic() >= deadline:
        raise CommandFailed("Command timed out")
      for key, _ in selector.select(min(0.1, max(0, deadline - time.monotonic()))):
        name = key.data
        if name == "stdin":
          if pending_input:
            try:
              count = os.write(key.fd, pending_input[:65536])
              pending_input = pending_input[count:]
            except BrokenPipeError:
              pending_input = memoryview(b"")
          if not pending_input:
            selector.unregister(key.fd)
            process.stdin.close()
          continue
        chunk = os.read(key.fd, min(65536, limits[name] + 1 - len(buffers[name])))
        if not chunk:
          selector.unregister(key.fd)
          continue
        buffers[name].extend(chunk)
        require(len(buffers[name]) <= limits[name], "Command output exceeds byte limit")
    remaining = max(0.001, deadline - time.monotonic())
    status = process.wait(timeout=remaining)
    return status, {key: bytes(value) for key, value in buffers.items()}
  finally:
    selector.close()
    if process is not None:
      try:
        os.killpg(process.pid, signal.SIGKILL)
      except ProcessLookupError:
        pass
      process.wait()
      for pipe in (process.stdout, process.stderr, process.stdin):
        if pipe is not None:
          pipe.close()
    for reader, writer in pipes.values():
      for descriptor in (reader, writer):
        try:
          os.close(descriptor)
        except OSError:
          pass


def command(arguments, limit=REF_LIMIT, seconds=READ_SECONDS, input_data=None):
  status, output = capture(arguments, limit, seconds, input_data)
  if status != 0:
    raise CommandFailed("Command failed: " + Path(arguments[0]).name)
  return output["stdout"]


def git(root, *args, limit=REF_LIMIT, input_data=None):
  return command(["git", "-C", str(root), *args], limit=limit, input_data=input_data)


def remote_key(value):
  value = value.strip()
  if re.fullmatch(r"[^/@:]+@[^/:]+:[^\s]+", value):
    host, repository = value.split("@", 1)[1].split(":", 1)
  else:
    parts = urlsplit(value)
    require(parts.scheme in ("https", "ssh") and parts.hostname and not parts.password and
            not parts.query and not parts.fragment and (parts.scheme != "https" or not parts.username), "Invalid Git destination")
    host, repository = parts.hostname, parts.path.lstrip("/")
    if parts.scheme == "https" and parts.port not in (None, 443):
      host += ":" + str(parts.port)
  return host.lower(), repository.removesuffix(".git")


def source(root, expected=None, remote=True, settings_output=None):
  commit = git(root, "rev-parse", "HEAD").decode().strip()
  require(re.fullmatch(r"[0-9a-f]{40}", commit) and (expected is None or expected == commit), "Captured source changed")
  config = settings(root, commit)
  require(git(root, "branch", "--show-current").strip() == b"main", "Release requires main")
  require(not git(root, "status", "--porcelain", "--untracked-files=all"), "Release requires a clean checkout")
  for ignored in (".template-operation.lock", ".release-template/probe"):
    git(root, "check-ignore", "--quiet", ignored)
  origin = urlsplit(config["gitea"])
  for arguments in (("remote", "get-url", "--all", "origin"), ("remote", "get-url", "--push", "--all", "origin")):
    destinations = git(root, *arguments).decode().splitlines()
    require(len(destinations) == 1, "Require exactly one Git destination")
    destination = destinations[0].strip()
    ssh = destination.startswith("ssh://") or re.fullmatch(r"[^/@:]+@[^/:]+:[^\s]+", destination)
    host = origin.hostname.lower()
    if not ssh and origin.port not in (None, 443):
      host += ":" + str(origin.port)
    require(remote_key(destination) == (host, config["repository"]), "Git destination differs")
  if remote:
    values = git(root, "ls-remote", "origin", "refs/heads/main").decode().split()
    require(values == [commit, "refs/heads/main"], "Remote main differs; push source separately")
  require(git(root, "rev-parse", "HEAD").decode().strip() == commit, "Captured source changed")
  if settings_output is not None:
    write(settings_output, config)
  return commit


def blob(root, commit, name, limit=ANNOTATION_LIMIT):
  path_text(name)
  tree = git(root, "--literal-pathspecs", "ls-tree", "-z", commit, "--", name, limit=ANNOTATION_LIMIT)
  entries = tree.rstrip(b"\x00").split(b"\x00")
  require(len(entries) == 1 and b"\t" in entries[0], "Input must be a regular committed blob")
  fields, filename = entries[0].split(b"\t", 1)
  mode, kind, oid = fields.decode().split()
  require(mode in ("100644", "100755") and kind == "blob" and filename.decode() == name, "Input must be a regular committed blob")
  require(int(git(root, "cat-file", "-s", oid)) <= limit, "Committed input exceeds byte limit")
  return git(root, "cat-file", "blob", oid, limit=limit)


def notes(root, commit, config):
  text = blob(root, commit, config["notes"]).decode("utf-8").replace("\r\n", "\n").replace("\r", "\n").rstrip("\n") + "\n"
  require(text.startswith("# Release " + config["tag"] + "\n") and len(text.splitlines()) > 2 and
          "\x00" not in text, "Invalid release notes heading/content")
  return text


def auth(root, work):
  # Authentication uses only the run-owned, already compared input capture.
  config = document(Path(work) / "settings.json")
  username = os.environ.get("GIT_USERNAME", config["username"])
  require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", username), "Invalid login")
  token_path = Path(os.environ.get("GIT_TOKEN", config["token_file"])).expanduser()
  if not token_path.is_absolute():
    token_path = Path(root) / token_path
  require(not token_path.resolve().is_relative_to(Path(root).resolve()), "Keep credentials outside the project")
  descriptor = os.open(token_path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
  with os.fdopen(descriptor, "rb") as source_file:
    metadata = os.fstat(source_file.fileno())
    require(stat.S_ISREG(metadata.st_mode) and metadata.st_uid == os.getuid() and
            metadata.st_mode & 0o077 == 0 and metadata.st_mode & 0o400, "Token file must be owned, private, and regular")
    raw = source_file.read(4097)
  require(len(raw) <= 4096, "Token file exceeds size bound")
  token = raw.decode().strip()
  require(re.fullmatch(r"[A-Za-z0-9._~-]+", token), "Malformed token file")
  work = Path(work)
  (work / "token").write_text(token)
  (work / "login").write_text(username)
  (work / "api.curl").write_text('header = "Authorization: token ' + token + '"\n')
  basic = base64.b64encode((username + ":" + token).encode()).decode()
  (work / "registry.curl").write_text('header = "Authorization: Basic ' + basic + '"\n')
  for path in work.iterdir():
    if path.is_file():
      path.chmod(0o600)


def plugin_identity():
  """Ask Docker which plugin it selected; never infer selection from version or PATH."""
  inventory = decode(command(["docker", "info", "--format", "{{json .ClientInfo.Plugins}}"], CONFIG_LIMIT))
  require(isinstance(inventory, list), "Docker client plugin inventory unavailable")
  matches = [entry for entry in inventory if isinstance(entry, dict) and entry.get("Name") == "buildx"]
  require(len(matches) == 1 and not matches[0].get("Err"), "Buildx plugin selection is ambiguous or invalid")
  selected = matches[0].get("Path")
  require(isinstance(selected, str) and Path(selected).is_absolute(), "Buildx needs an absolute selected path")
  path = Path(selected).resolve(strict=True)
  # Bound hashing without assuming that a native Buildx binary fits the JSON input budget.
  with path.open("rb") as source_file:
    before = os.fstat(source_file.fileno())
    require(stat.S_ISREG(before.st_mode) and os.access(path, os.X_OK) and before.st_size <= 268435456,
            "Buildx must be a bounded regular executable")
    checksum = hashlib.sha256()
    size = 0
    for chunk in iter(lambda: source_file.read(1048576), b""):
      size += len(chunk)
      require(size <= 268435456, "Buildx exceeds hashing byte limit")
      checksum.update(chunk)
    after = os.fstat(source_file.fileno())
  identity = lambda metadata: (metadata.st_dev, metadata.st_ino, metadata.st_size, metadata.st_mtime_ns, metadata.st_mode)
  require(size == before.st_size and identity(before) == identity(after) == identity(path.stat()), "Buildx changed during discovery")
  return {"path": str(path), "device": after.st_dev, "inode": after.st_ino, "size": after.st_size,
          "mtime": after.st_mtime_ns, "digest": "sha256:" + checksum.hexdigest()}


def registry_security(info, authority, endpoint):
  """Retain the legacy fail-closed daemon policy, independent of curl HTTPS trust."""
  require(isinstance(info, dict) and isinstance(info.get("IndexConfigs"), dict) and
          isinstance(info.get("InsecureRegistryCIDRs"), list), "Daemon registry security metadata unavailable")
  entry = info["IndexConfigs"].get(authority)
  require(entry is None or isinstance(entry, dict) and entry.get("Secure") is True,
          "Target registry is configured as insecure")
  host = urlsplit("https://" + authority).hostname
  try:
    try:
      addresses = {ipaddress.ip_address(host)}
    except ValueError:
      addresses = {ipaddress.ip_address(item[4][0]) for item in socket.getaddrinfo(host, None)}
    networks = [ipaddress.ip_network(value) for value in info["InsecureRegistryCIDRs"]]
  except (OSError, ValueError, TypeError):
    raise Refusal("Cannot verify target DNS/CIDR security") from None
  require(addresses and not any(address in network for address in addresses for network in networks),
          "Target registry resolves inside an insecure registry CIDR")
  if not endpoint.startswith("unix://") and entry is None:
    try:
      ipaddress.ip_address(host)
    except ValueError:
      raise Refusal("Remote daemon DNS is unverifiable without an explicitly secure target") from None
  return {"registry": info, "addresses": sorted(str(address) for address in addresses)}


def connection():
  context = command(["docker", "context", "show"], ANNOTATION_LIMIT).decode().strip()
  require(context and not re.search(r"[\x00-\x20\x7f]", context), "Invalid Docker context")
  explicit = os.environ.get("DOCKER_CONTEXT")
  host = os.environ.get("DOCKER_HOST")
  if context == "default" and not explicit and host:
    endpoint = host
  else:
    records = decode(command(["docker", "context", "inspect", context], CONFIG_LIMIT))
    require(isinstance(records, list) and len(records) == 1, "Docker context metadata unavailable")
    selected = records[0]["Endpoints"]["docker"]
    require(selected.get("SkipTLSVerify", False) is False, "Docker context disables TLS verification")
    endpoint = selected["Host"]
    if endpoint.startswith("tcp://"):
      require(bool(records[0].get("TLSMaterial", {}).get("docker")),
              "TCP Docker context has no verifiable TLS material")
  require(isinstance(endpoint, str) and endpoint, "Docker endpoint unavailable")
  if endpoint.startswith("tcp://"):
    require(bool(os.environ.get("DOCKER_TLS_VERIFY")) or context != "default",
            "Remote Docker connection must verify TLS")
  else:
    require(endpoint.startswith(("unix://", "ssh://")), "Unsupported Docker endpoint transport")
  return context, endpoint


def builder_evidence(name=None):
  text = command(["docker", "buildx", "inspect", *([name] if name else [])], CONFIG_LIMIT).decode()
  header, separator, nodes = text.partition("\nNodes:")
  require(separator, "Builder identity unavailable")
  def single(label, source):
    values = re.findall(r"^" + re.escape(label) + r":\s*(\S[^\n]*)$", source, re.MULTILINE)
    require(len(values) == 1, "Ambiguous builder " + label)
    return values[0].strip()
  builder = single("Name", header)
  driver = single("Driver", header)
  require(name is None or builder == name, "Selected builder changed")
  # A mounted buildkitd.toml does not prove which bytes a running container loaded.
  # Without authoritative loaded configuration, independent BuildKit trust is unprovable.
  require(driver == "docker", "Builder trust uninspectable: only native docker driver is verified; docker-container/remote/kubernetes refused")
  require(not re.search(r"^\s*(?:BuildKit daemon flags|Driver Options):", text, re.MULTILINE),
          "Builder overrides are not supported")
  node = single("Name", nodes)
  endpoint = single("Endpoint", nodes)
  require(single("Status", nodes) == "running", "Builder must already be running")
  matches = re.findall(r"^\s*Platforms:\s*(.+)$", nodes, re.MULTILINE)
  advertised = {value.strip().rstrip("*") for line in matches for value in line.split(",")}
  require(set(PLATFORMS) <= advertised, "Builder must advertise linux/amd64 and linux/arm64")
  return {"name": builder, "driver": driver, "node": node, "endpoint": endpoint}


def docker_evidence(root, builder=None):
  plugin = plugin_identity()
  context, endpoint = connection()
  selected = builder_evidence(builder)
  require(selected["endpoint"] in (context, endpoint), "Builder uses a different daemon trust boundary")
  info = decode(command(["docker", "info", "--format", "{{json .RegistryConfig}}"], CONFIG_LIMIT))
  engine = decode(command(["docker", "info", "--format", "{{json .ID}}"], ANNOTATION_LIMIT))
  require(isinstance(engine, str) and engine, "Docker daemon identity unavailable")
  trust = registry_security(info, urlsplit(settings(root)["gitea"]).netloc, endpoint)
  return {"plugin": plugin, "context": context, "endpoint": endpoint, "engine": engine, "builder": selected, "trust": trust}


def docker_prepare(root, work):
  work = Path(work)
  captured = docker_evidence(root)
  write(work / "docker-evidence.json", captured)
  original = Path(os.environ.get("DOCKER_CONFIG") or str(Path.home() / ".docker"))
  private = work / "docker"
  isolate_docker(original, private, captured["plugin"])


def isolate_docker(original, private, plugin):
  """Preserve only connection metadata and the exact selected plugin, never auth/helpers."""
  private.mkdir()
  write(private / "config.json", {"auths": {}})
  if (original / "contexts").is_dir():
    shutil.copytree(original / "contexts", private / "contexts")
  plugins = private / "cli-plugins"
  plugins.mkdir()
  (plugins / "docker-buildx").symlink_to(plugin["path"])


def docker_check(root, work):
  captured = document(Path(work) / "docker-evidence.json")
  current = docker_evidence(root, captured["builder"]["name"])
  require(current == captured, "Docker plugin, connection, builder, or trust evidence changed")
  command(["docker", "buildx", "version"], ANNOTATION_LIMIT)


def http(work, method, url, auth_name="api.curl", payload=None, limit=API_LIMIT, seconds=READ_SECONDS):
  require(urlsplit(url).scheme == "https", "HTTPS is required")
  args = ["curl", "-q", "--silent", "--show-error", "--proto", "=https", "--max-time", str(seconds),
          "--config", str(Path(work) / auth_name), "--request", method,
          "--header", "Accept: application/json, application/vnd.oci.image.index.v1+json, application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.list.v2+json, application/vnd.docker.distribution.manifest.v2+json",
          "--dump-header", "{headers}", "--output", "{body}", "--write-out", "%{http_code}"]
  if payload is not None:
    args += ["--header", "Content-Type: application/json", "--data-binary", "@" + str(payload)]
  args += [url]
  status, output = capture(args, 16, seconds, streams={"body": limit, "headers": ANNOTATION_LIMIT})
  if status != 0:
    raise CommandFailed("HTTPS request failed; inspect trust/connectivity")
  require(re.fullmatch(b"[0-9]{3}", output["stdout"]), "Invalid HTTP status")
  code = int(output["stdout"])
  require(code in (200, 201, 401, 404), "Unexpected HTTP status " + str(code))
  headers = {}
  for line in output["headers"].decode("iso-8859-1").splitlines():
    if line.startswith("HTTP/"):
      headers = {}
    elif ":" in line:
      key, value = line.split(":", 1)
      key = key.lower().strip()
      require(key not in headers or key not in ("docker-content-digest", "www-authenticate"), "Duplicate HTTP evidence header")
      headers[key] = value.strip()
  return code, headers, output["body"]


def registry(work, origin, image, kind, reference, missing=False):
  repository = image.split("/", 1)[1]
  route = "/v2/" + repository + "/" + kind + "/" + quote(reference, safe="")
  limit = API_LIMIT if kind == "manifests" else CONFIG_LIMIT
  status, headers, data = http(work, "GET", origin + route, "registry.curl", limit=limit)
  if status == 401:
    challenge = headers.get("www-authenticate", "")
    require(challenge.lower().startswith("bearer "), "Unsupported registry challenge")
    fields = dict(re.findall(r'([a-z]+)="([^"\r\n]*)"', challenge))
    realm = urlsplit(fields.get("realm", ""))
    base = urlsplit(origin)
    require((realm.scheme, realm.netloc) == (base.scheme, base.netloc) and not realm.username and
            not realm.password and not realm.fragment and realm.path.startswith("/") and not realm.path.startswith("//"),
            "Registry token realm must be same-origin")
    query = urlencode({"service": fields.get("service", ""), "scope": "repository:" + repository + ":pull"})
    url = origin + realm.path + "?" + (realm.query + "&" if realm.query else "") + query
    token_status, _, response = http(work, "GET", url, "registry.curl", limit=CONFIG_LIMIT)
    require(token_status == 200, "Registry authentication failed")
    token = decode(response)
    value = token.get("token", token.get("access_token")) if isinstance(token, dict) else None
    require(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9._~-]+", value), "Invalid registry token")
    (Path(work) / "bearer.curl").write_text('header = "Authorization: Bearer ' + value + '"\n')
    status, headers, data = http(work, "GET", origin + route, "bearer.curl", limit=limit)
  if status == 404 and missing:
    return None
  require(status == 200, "Registry evidence unavailable")
  actual = sha(data)
  require(not reference.startswith("sha256:") or actual == reference, "Registry object digest differs")
  advertised = headers.get("docker-content-digest")
  require(advertised is None or advertised == actual, "Registry digest header differs")
  return actual, decode(data)


def image(work, config, reference, commit, missing=False):
  result = registry(work, config["gitea"], config["image"], "manifests", reference, missing)
  if result is None:
    return ""
  root, index = result
  require(isinstance(index, dict) and index.get("schemaVersion") == 2 and
          index.get("mediaType") in ("application/vnd.oci.image.index.v1+json", "application/vnd.docker.distribution.manifest.list.v2+json") and
          isinstance(index.get("manifests"), list) and len(index["manifests"]) == 2, "Expected two-platform image index")
  seen = set()
  for member in index["manifests"]:
    require(isinstance(member, dict) and digest(member.get("digest")) and isinstance(member.get("platform"), dict), "Invalid index member")
    platform = member["platform"].get("os", "") + "/" + member["platform"].get("architecture", "")
    require(platform in PLATFORMS and platform not in seen and not member["platform"].get("variant"), "Invalid image platforms")
    seen.add(platform)
    _, manifest = registry(work, config["gitea"], config["image"], "manifests", member["digest"])
    require(isinstance(manifest, dict) and manifest.get("schemaVersion") == 2 and
            isinstance(manifest.get("config"), dict) and digest(manifest["config"].get("digest")), "Invalid platform manifest")
    _, content = registry(work, config["gitea"], config["image"], "blobs", manifest["config"]["digest"])
    require(isinstance(content, dict) and content.get("os", "") + "/" + content.get("architecture", "") == platform,
            "Configuration platform differs")
    labels = content.get("config", {}).get("Labels", {})
    require(isinstance(labels, dict) and labels.get("org.opencontainers.image.revision") == commit and
            labels.get("org.opencontainers.image.version") == config["version"] and
            labels.get("org.opencontainers.image.source") == config["gitea"] + "/" + config["repository"], "Image labels differ")
  return root


def inventory(root, work, config):
  started = time.monotonic()
  pages = items = size = 0
  release = None
  for resource in ("releases", "tags"):
    fingerprints, identities = set(), set()
    for page in range(1, PAGE_LIMIT + 1):
      pages += 1
      remaining = 600 - (time.monotonic() - started)
      require(pages <= PAGE_LIMIT and remaining > 0, "Inventory budget exceeded")
      url = config["gitea"] + "/api/v1/repos/" + config["repository"] + "/" + resource + "?" + urlencode({"page": page, "limit": 100})
      status, _, data = http(work, "GET", url, seconds=min(READ_SECONDS, remaining))
      require(status == 200, "Inventory unavailable")
      size += len(data)
      require(size <= INVENTORY_LIMIT and time.monotonic() - started < 600, "Inventory budget exceeded")
      values = decode(data)
      require(isinstance(values, list) and len(values) <= 100, "Expected paginated array")
      items += len(values)
      require(items <= ITEM_LIMIT, "Inventory item limit exceeded")
      if not values:
        break
      fingerprint = sha(canonical(values))
      require(fingerprint not in fingerprints, "Pagination did not advance")
      fingerprints.add(fingerprint)
      for value in values:
        require(isinstance(value, dict), "Invalid inventory record")
        name = value.get("tag_name") if resource == "releases" else value.get("name")
        require(isinstance(name, str) and name not in identities, "Duplicate/invalid inventory identity")
        identities.add(name)
        if resource == "releases":
          require(type(value.get("draft")) is bool and type(value.get("prerelease")) is bool, "Invalid release state")
          if name == config["tag"]:
            release = value
          if not value["draft"] and not value["prerelease"]:
            require(name.startswith("v") and version(name[1:]) <= version(config["version"]), "Newer or unrecognized publication")
    else:
      raise Refusal("Inventory has no terminal page")
  remaining = 600 - (time.monotonic() - started)
  require(remaining > 0, "Inventory timed out")
  refs = command(["git", "-C", str(root), "ls-remote", "--tags", "origin"], REF_LIMIT, min(READ_SECONDS, remaining))
  size += len(refs)
  require(size <= INVENTORY_LIMIT and time.monotonic() - started < 600, "Inventory budget exceeded")
  advertised = {}
  for line in refs.decode().splitlines():
    fields = line.split()
    require(len(fields) == 2 and re.fullmatch(r"[0-9a-f]{40}", fields[0]) and fields[1].startswith("refs/tags/") and
            fields[1] not in advertised, "Malformed tag advertisement")
    advertised[fields[1]] = fields[0]
  items += len(advertised)
  require(items <= ITEM_LIMIT, "Inventory item limit exceeded")
  ref = "refs/tags/" + config["tag"]
  require(ref in advertised or ref + "^{}" not in advertised, "Missing direct tag advertisement")
  return {"release": release, "object": advertised.get(ref), "commit": advertised.get(ref + "^{}")}


class PackageInspection:
  """One bounded, same-origin package evidence pass; no remote mutation here."""

  def __init__(self, work, config):
    self.work, self.config = work, config
    self.owner, self.repo = config["repository"].split("/")
    self.name = config["image"].split("/")[-1]
    origin = urlsplit(config["gitea"])
    require(origin.scheme == "https" and config["image"].startswith(origin.netloc + "/" + self.owner + "/") and
            re.fullmatch(r"[a-z0-9][a-z0-9._-]*", self.name), "Invalid package target")
    self.base = "/api/v1/packages/" + quote(self.owner, safe="")
    self.route = self.base + "/container/" + quote(self.name, safe="")
    self.started, self.size, self.items = time.monotonic(), 0, 0

  def get(self, route):
    require(route.startswith("/api/v1/") and not route.startswith("//"), "Invalid package API route")
    remaining = 600 - (time.monotonic() - self.started)
    require(remaining > 0, "Package inventory timed out")
    status, _, raw = http(self.work, "GET", self.config["gitea"] + route, seconds=min(READ_SECONDS, remaining))
    self.size += len(raw)
    require(len(raw) <= API_LIMIT and self.size <= INVENTORY_LIMIT and
            time.monotonic() - self.started < 600, "Package inventory byte/time budget exceeded")
    require(status == 200, "Package evidence unavailable")
    return decode(raw)

  def rows(self, values):
    require(isinstance(values, list), "Expected package array")
    self.items += len(values)
    require(self.items <= ITEM_LIMIT, "Package inventory item limit exceeded")

  def target(self):
    value = self.get("/api/v1/repos/" + quote(self.owner, safe="") + "/" + quote(self.repo, safe=""))
    require(isinstance(value, dict) and type(value.get("id")) is int and value["id"] > 0 and
            value.get("full_name") == self.config["repository"] and value.get("has_packages") is True,
            "Repository package target differs")
    owner = value.get("owner")
    require(isinstance(owner, dict) and owner.get("login") == self.owner and
            type(owner.get("id")) is int and owner["id"] > 0, "Repository owner differs")
    return {"id": value["id"], "full_name": value["full_name"], "owner_id": owner["id"], "owner": owner["login"]}

  def version(self, value, target):
    require(isinstance(value, dict) and type(value.get("id")) is int and value["id"] > 0 and
            isinstance(value.get("version"), str) and value["version"] and value["version"] not in (".", "..") and
            not re.search(r"[\x00-\x1f\x7f]", value["version"]) and
            isinstance(value.get("created_at"), str) and value["created_at"], "Invalid package version identity")
    require(value.get("name") == self.name and value.get("type") == "container" and
            isinstance(value.get("owner"), dict) and value["owner"].get("login") == self.owner and
            type(value["owner"].get("id")) is int and value["owner"]["id"] == target["owner_id"], "Package owner/scope differs")
    require("repository" in value, "Missing package association")
    repo = value["repository"]
    require(repo is None or (isinstance(repo, dict) and type(repo.get("id")) is int and
            repo["id"] == target["id"] and repo.get("full_name") == target["full_name"]), "Foreign package association")
    return {key: value[key] for key in ("id", "version", "created_at", "name", "type")} | {
      "owner_id": target["owner_id"], "repository": None if repo is None else target["id"]}

  def files(self, route):
    values = self.get(route + "/files")
    self.rows(values)
    require(values, "Package file evidence missing")
    result, identities, names = [], set(), set()
    for value in values:
      require(isinstance(value, dict) and type(value.get("id")) is int and value["id"] > 0 and
              value["id"] not in identities and isinstance(value.get("name"), str) and value["name"] and value["name"] not in names and
              type(value.get("size")) is int and value["size"] >= 0 and
              isinstance(value.get("sha256"), str) and re.fullmatch(r"[0-9a-f]{64}", value["sha256"]),
              "Invalid/duplicate package file evidence")
      identities.add(value["id"])
      names.add(value["name"])
      result.append({key: value[key] for key in ("id", "name", "size", "sha256")})
    return sorted(result, key=lambda item: item["id"])

  def inspect(self, expected=None, content=False):
    target = self.target()
    require(expected is None or target == expected, "Repository package identity changed")
    versions, ids, names, fingerprints, states = [], set(), set(), set(), set()
    for page in range(1, PAGE_LIMIT + 1):
      values = self.get(self.base + "?" + urlencode({"type": "container", "q": self.name, "limit": 100, "page": page}))
      self.rows(values)
      require(len(values) <= 100, "Package page exceeds limit")
      if not values:
        break
      fingerprint = sha(canonical(values))
      require(fingerprint not in fingerprints, "Package pagination did not advance")
      fingerprints.add(fingerprint)
      for value in values:
        require(isinstance(value, dict) and isinstance(value.get("name"), str) and
                value.get("type") == "container" and isinstance(value.get("owner"), dict) and
                value["owner"].get("login") == self.owner and value["owner"].get("id") == target["owner_id"],
                "Malformed package candidate")
        if value["name"] != self.name:
          continue
        item = self.version(value, target)
        require(item["id"] not in ids and item["version"] not in names, "Duplicate package version")
        ids.add(item["id"])
        names.add(item["version"])
        states.add("unassociated" if item["repository"] is None else "linked")
        if content:
          route = self.route + "/" + quote(item["version"], safe="")
          detail = self.get(route)
          self.items += 1
          require(self.items <= ITEM_LIMIT, "Package inventory item limit exceeded")
          require(self.version(detail, target) == item, "Package list/detail differs")
          item["files"] = self.files(route)
        versions.append(item)
    else:
      raise Refusal("Package inventory has no terminal page")
    require(len(states) <= 1, "Inconsistent package association")
    return {"target": target, "state": next(iter(states)) if states else "absent",
            "versions": sorted(versions, key=lambda item: item["id"])}


def package_check(work, config, mode, initial=False):
  path = Path(work) / "package-target.json"
  evidence = PackageInspection(work, config).inspect(None if initial else document(path))
  allowed = {"absent", "unassociated", "linked"} if mode == "fresh" else {"unassociated", "linked"} if mode == "present" else {"linked"}
  require(mode in ("fresh", "present", "linked") and evidence["state"] in allowed, "Required package association missing")
  if initial:
    write(path, evidence["target"])
  return evidence


def ensure_package(root, work, commit, config):
  result_path = Path(work) / "package-result.json"
  target = document(Path(work) / "package-target.json")
  evidence = PackageInspection(work, config).inspect(target)
  require(evidence["state"] != "absent", "Prepared package is absent")
  if result_path.exists():
    require(evidence["state"] == "linked", "Confirmed package association changed")
    return document(result_path)
  result = {"repository": target["full_name"], "state": "already linked", "writes": 0}
  if evidence["state"] == "unassociated":
    before = PackageInspection(work, config).inspect(target, content=True)
    require(before["state"] == "unassociated" and
            PackageInspection(work, config).inspect(target, content=True) == before, "Package changed before linking")
    source(root, commit, remote=False)
    require(settings(root, commit) == config, "Captured package settings changed")
    operation = PackageInspection(work, config)
    result |= {"state": "linked and verified", "writes": 1}
    try:
      status, _, body = http(work, "POST", config["gitea"] + operation.route + "/-/link/" + quote(operation.repo, safe=""))
      require(status == 201 and body == b"", "Unexpected package link response; inspect without retry")
    except CommandFailed:
      result["state"] = "linked; lost response reconciled"
    after = PackageInspection(work, config).inspect(target, content=True)
    expected = before | {"state": "linked", "versions": [item | {"repository": target["id"]} for item in before["versions"]]}
    require(after == expected, "Package link/content not confirmed; inspect without retry or rollback")
  write(result_path, result)
  return result


def base_identity(root, commit, config):
  text = notes(root, commit, config)
  return {"format": "container-release-bash/1", "repository": config["repository"], "version": config["version"],
          "tag": config["tag"], "commit": commit, "config": config["config_hash"], "scripts": config["script_hash"],
          "image": config["image"], "platforms": PLATFORMS, "notes": {"path": config["notes"], "digest": sha(text.encode())}}


def tag_bytes(value):
  return ("object " + value["commit"] + "\ntype commit\ntag " + value["tag"] +
          "\ntagger Release template <release-template@localhost> 0 +0000\n\n" + MARKER).encode() + canonical(value) + b"\n"


def create_tag(root, value):
  oid = git(root, "mktag", input_data=tag_bytes(value)).decode().strip()
  require(re.fullmatch(r"[0-9a-f]{40}", oid), "Invalid tag object ID")
  local = git(root, "tag", "--list", value["tag"]).strip()
  if local:
    require(git(root, "rev-parse", "refs/tags/" + value["tag"]).decode().strip() == oid, "Local tag conflicts")
  return oid


def inspect_tag(root, commit, oid, config):
  require(re.fullmatch(r"[0-9a-f]{40}", oid), "Invalid advertised tag")
  require(git(root, "cat-file", "-t", oid).strip() == b"tag" and
          int(git(root, "cat-file", "-s", oid)) <= ANNOTATION_LIMIT, "Expected bounded annotated tag")
  raw = git(root, "cat-file", "tag", oid, limit=ANNOTATION_LIMIT)
  _, message = raw.split(b"\n\n", 1)
  require(message.startswith(MARKER.encode()), "Different tag identity format")
  value = decode(message[len(MARKER):])
  base = base_identity(root, commit, config)
  require(isinstance(value, dict) and set(value) == set(base) | {"digest", "predecessor"} and
          all(value[k] == v for k, v in base.items()) and digest(value["digest"]) and
          (value["predecessor"] is None or digest(value["predecessor"])), "Conflicting publication identity")
  require(raw == tag_bytes(value) and create_tag(root, value) == oid, "Different canonical tag bytes")
  return value


def release_check(record, root, commit, config):
  require(isinstance(record, dict) and record.get("tag_name") == config["tag"] and record.get("draft") is False and
          record.get("prerelease") is False and record.get("name") == config["tag"] and
          isinstance(record.get("body"), str), "Release identity/state differs")
  body = record["body"].replace("\r\n", "\n").replace("\r", "\n").rstrip("\n") + "\n"
  require(body == notes(root, commit, config), "Release notes differ")


def snapshot(root, commit, destination):
  target = Path(destination)
  target.mkdir()
  archive_path = target.parent / "source.tar"
  # Source is local and captured; archive is not a network response or a Docker export.
  with archive_path.open("wb") as output:
    result = subprocess.run(["git", "-C", root, "archive", "--format=tar", commit], stdout=output,
                            stderr=subprocess.DEVNULL, timeout=60)
  require(result.returncode == 0, "Cannot export captured source")
  with tarfile.open(archive_path) as archive:
    for entry in archive:
      path_text(entry.name.rstrip("/"))
      path = target / entry.name
      require(path.resolve().is_relative_to(target.resolve()), "Source archive escapes snapshot")
      if entry.isdir():
        path.mkdir(parents=True, exist_ok=True)
      elif entry.isfile():
        path.parent.mkdir(parents=True, exist_ok=True)
        with archive.extractfile(entry) as source_file, path.open("wb") as output:
          shutil.copyfileobj(source_file, output)
        path.chmod(entry.mode & 0o777)
      elif entry.issym():
        require(not Path(entry.linkname).is_absolute() and
                (path.parent / entry.linkname).resolve().is_relative_to(target.resolve()), "Source symlink escapes snapshot")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.symlink_to(entry.linkname)
      else:
        raise Refusal("Unsupported source archive entry")
  archive_path.unlink()


def dispatch(args):
  action, *args = args
  if action == "settings":
    write(args[1], settings(args[0]))
  elif action == "field":
    value = document(args[0])
    for key in args[1].split("."):
      value = value[key]
    print("" if value is None else value if isinstance(value, str) else canonical(value).decode())
  elif action == "source":
    print(source(args[0], args[1] if len(args) > 1 else None))
  elif action == "source-local":
    print(source(args[0], remote=False, settings_output=args[1]))
  elif action == "source-check":
    source(args[0], args[1], remote=False)
  elif action == "auth":
    auth(*args)
  elif action == "docker-prepare":
    docker_prepare(*args)
  elif action == "docker-check":
    docker_check(*args)
  elif action == "run":
    limit, seconds, output, *arguments = args
    Path(output).write_bytes(command(arguments, int(limit), float(seconds)))
  elif action == "run-input":
    limit, seconds, output, source_file, *arguments = args
    Path(output).write_bytes(command(arguments, int(limit), float(seconds), read(source_file, 4096)))
  elif action == "http":
    work, method, url, output, *payload = args
    status, _, data = http(work, method, url, payload=payload[0] if payload else None)
    require(status in (200, 201, 404), "Authentication failed")
    Path(output).write_bytes(data)
    print(status)
  elif action == "image":
    root, work, reference, commit, *missing = args
    print(image(work, document(Path(work) / "settings.json"), reference, commit, bool(missing)))
  elif action == "resolve":
    root, work, reference = args
    config = document(Path(work) / "settings.json")
    result = registry(work, config["gitea"], config["image"], "manifests", reference, True)
    print(result[0] if result else "")
  elif action == "inventory":
    root, work, output = args
    write(output, inventory(root, work, document(Path(work) / "settings.json")))
  elif action in ("package-start", "package-check"):
    work, mode = args
    package_check(work, document(Path(work) / "settings.json"), mode, initial=action == "package-start")
  elif action == "package-ensure":
    root, work, commit = args
    ensure_package(root, work, commit, document(Path(work) / "settings.json"))
  elif action == "make-tag":
    root, commit, reference, predecessor, output = args
    require(digest(reference) and (not predecessor or digest(predecessor)), "Invalid image digest")
    value = base_identity(root, commit, settings(root, commit)) | {"digest": reference, "predecessor": predecessor or None}
    write(output, value)
    print(create_tag(root, value))
  elif action == "inspect-tag":
    root, commit, oid, output = args
    write(output, inspect_tag(root, commit, oid, settings(root, commit)))
  elif action == "release-check":
    root, commit, record = args
    release_check(document(record), root, commit, settings(root, commit))
  elif action == "payload":
    root, commit, output = args
    config = settings(root, commit)
    write(output, {"tag_name": config["tag"], "target_commitish": commit, "name": config["tag"],
                   "body": notes(root, commit, config), "draft": False, "prerelease": False})
  elif action == "snapshot":
    snapshot(*args)
  elif action == "metadata":
    require(document(args[0]).get("containerimage.digest") == args[1], "Build metadata differs")
  elif action == "platforms":
    matches = re.findall(r"^\s*Platforms:\s*(.+)$", read(args[0]).decode(), re.MULTILINE)
    advertised = {value.strip().rstrip("*") for line in matches for value in line.split(",")}
    require(set(PLATFORMS) <= advertised, "Builder must advertise linux/amd64 and linux/arm64")
  elif action == "locked":
    root, script = args
    path = Path(root) / ".template-operation.lock"
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
      fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
      environment = os.environ | {"RELEASE_LOCK_FD": str(fd)}
      child = subprocess.Popen(["bash", script], env=environment, pass_fds=(fd,), start_new_session=True)
      def forward(number, _frame):
        try:
          os.killpg(child.pid, number)
        except ProcessLookupError:
          pass
      signal.signal(signal.SIGTERM, forward)
      signal.signal(signal.SIGINT, forward)
      return child.wait()
    finally:
      os.close(fd)
  elif action == "lock-check":
    fd = int(os.environ["RELEASE_LOCK_FD"])
    path = Path(args[0]) / ".template-operation.lock"
    require(not path.is_symlink() and os.fstat(fd).st_ino == path.stat().st_ino and
            os.fstat(fd).st_dev == path.stat().st_dev, "Invalid inherited release lock")
    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
  else:
    raise Refusal("Unknown data-helper action")
  return 0


if __name__ == "__main__":
  def interrupted(_number, _frame):
    raise Refusal("Operation interrupted")
  signal.signal(signal.SIGTERM, interrupted)
  signal.signal(signal.SIGINT, interrupted)
  try:
    require(sys.version_info >= (3, 11), "Python 3.11 or later is required")
    sys.exit(dispatch(sys.argv[1:]))
  except (Refusal, OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, RecursionError, subprocess.SubprocessError) as exc:
    # Never relay raw remote bodies, command stderr, config values, or credential paths.
    print("Release stopped: " + (str(exc) if isinstance(exc, Refusal) else "Invalid or unavailable input"), file=sys.stderr)
    sys.exit(2 if isinstance(exc, CommandFailed) else 1)
