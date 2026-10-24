#!/usr/bin/env python3
"""Test-only command ports. State and Git remotes are exclusively owned temporary fixtures."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.parse import parse_qs, unquote, urlsplit

from docker_selection import default_endpoint, host_tls_material, select_builder, select_context


base = Path(os.environ["BASH_TEST_STATE"])
state_path = base / "state.json"
state = json.loads(state_path.read_text())
arguments = sys.argv[1:]
tool = Path(sys.argv[0]).name


def save():
  state_path.write_text(json.dumps(state))


def event(name):
  with (base / "events").open("a") as log:
    log.write(name + "\n")


def encode(value):
  return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def store(value):
  data = encode(value)
  digest = "sha256:" + hashlib.sha256(data).hexdigest()
  state["objects"][digest] = data.decode()
  return digest


def package_version(name, reference):
  versions = state.setdefault("package_versions", {})
  if name not in versions:
    state["next_package_id"] = state.get("next_package_id", 40) + 1
    versions[name] = {"id": state["next_package_id"], "version": name,
                      "created_at": "2026-10-24T00:00:00Z", "name": "application", "type": "container",
                      "owner": {"id": 7, "login": "fixtures"}}
  item = versions[name]
  raw = state["objects"][reference].encode()
  item["files"] = [{"id": item["id"] * 10, "name": "manifest.json", "size": len(raw),
                    "sha256": hashlib.sha256(raw).hexdigest()}]


def package_fault(stage):
  if state.get("package_fault_stage") == stage:
    state["package_repository"] = {"id": 99, "full_name": "fixtures/foreign"}
    state.pop("package_fault_stage")
    event("package-foreign:" + stage)
    save()


def inject_input(stage):
  fault = state.get("inject_input")
  if fault and fault["stage"] == stage:
    state.pop("inject_input")
    root = Path(state["root"])
    subprocess.run(["/usr/bin/git", "-C", str(root), "update-index", "--assume-unchanged", "notes.md"], check=True)
    with (root / "notes.md").open("a") as output:
      output.write("\nHidden late note change.\n")
    event("input-change:" + stage)
    save()


def docker_selection():
  directory = Path(os.environ.get("DOCKER_CONFIG") or str(Path.home() / ".docker"))
  configuration = json.loads((directory / "config.json").read_text()) if (directory / "config.json").exists() else {}
  host = os.environ.get("DOCKER_HOST") or None
  context = select_context(os.environ, configuration)
  if context == "default":
    endpoint = default_endpoint(os.environ)
    tls = "host-tls" if host and os.environ.get("DOCKER_TLS_VERIFY") else "local"
    if tls == "host-tls":
      assert (Path(os.environ["DOCKER_CERT_PATH"]) / "ca.pem").read_text() == "fixture-host-ca"
  else:
    records = [path for path in (directory / "contexts/meta").glob("*/meta.json")
               if json.loads(path.read_text()).get("Name") == context]
    assert len(records) == 1, "Named context metadata must remain usable"
    metadata = json.loads(records[0].read_text())
    endpoint = metadata["Endpoints"]["docker"]["Host"]
    assert (directory / "contexts/tls" / records[0].parent.name / "docker/ca.pem").read_text() == "fixture-ca"
    tls = "context-tls"
  buildx = Path(os.environ.get("BUILDX_CONFIG") or str(directory / "buildx"))
  current = json.loads((buildx / "current").read_text()) if (buildx / "current").exists() else {}
  builder = select_builder(arguments, os.environ, current)
  return {"operation": arguments[:2], "context": context, "endpoint": endpoint, "tls": tls, "builder": builder,
          "tls_verify": os.environ.get("DOCKER_TLS_VERIFY"), "cert_path": os.environ.get("DOCKER_CERT_PATH")}


if tool == "git":
  if "remote" in arguments and "get-url" in arguments:
    print("https://192.0.2.10/" + ("foreign/project.git" if state.get("wrong_remote") else "fixtures/application.git"))
    if state.get("multiple_remotes"):
      print("https://foreign.invalid/fixtures/application.git")
    sys.exit(0)
  if "ls-remote" in arguments and "refs/heads/main" in arguments and state.get("wrong_main"):
    print("a" * 40 + "\trefs/heads/main")
    sys.exit(0)
  is_push = "push" in arguments
  if is_push:
    event("tag-push")
  tags = "ls-remote" in arguments and "--tags" in arguments
  pushed = "tag-push" in (base / "events").read_text().splitlines() if (base / "events").exists() else False
  if tags and pushed:
    state["post_push_scans"] = state.get("post_push_scans", 0) + 1
    fault = state.get("tag_change")
    promoted = "promote" in (base / "events").read_text().splitlines()
    if fault and ((fault["stage"] == "before_promotion" and state["post_push_scans"] == 2) or
                  (fault["stage"] == "before_release" and promoted)):
      state.pop("tag_change")
      event("tag-change:" + fault["stage"] + ":" + fault["kind"])
      reference = "refs/tags/v1.0.0"
      remote = ["/usr/bin/git", "--git-dir", str(base / "remote.git")]
      if fault["kind"] == "absent":
        subprocess.run([*remote, "update-ref", "-d", reference], check=True)
      elif fault["kind"] == "lightweight":
        commit = subprocess.check_output([*remote, "rev-parse", "main"], text=True).strip()
        subprocess.run([*remote, "update-ref", reference, commit], check=True)
      elif fault["kind"] == "changed":
        commit = subprocess.check_output([*remote, "rev-parse", "main"], text=True).strip()
        content = "object " + commit + "\ntype commit\ntag v1.0.0\ntagger Fixture <fixture@localhost> 0 +0000\n\nForeign annotation\n"
        oid = subprocess.check_output([*remote, "mktag"], input=content, text=True).strip()
        subprocess.run([*remote, "update-ref", reference, oid], check=True)
      elif fault["kind"] == "wrong_peel":
        state["wrong_peel"] = True
    save()
  if tags:
    result = subprocess.run(["/usr/bin/git", *arguments], capture_output=True)
    output = result.stdout
    if state.get("wrong_peel"):
      output = b"\n".join((b"a" * 40 + b"\t" + line.split(b"\t", 1)[1])
                          if line.endswith(b"refs/tags/v1.0.0^{}") else line for line in output.split(b"\n"))
    if pushed and state["post_push_scans"] == 1 and result.returncode == 0:
      event("tag-confirmed")
      state["confirmed_object"] = next(line.split()[0].decode() for line in output.splitlines()
                                       if line.endswith(b"\trefs/tags/v1.0.0"))
      save()
    sys.stdout.buffer.write(output)
    sys.stderr.buffer.write(result.stderr)
  else:
    result = subprocess.run(["/usr/bin/git", *arguments])
  if is_push and state.pop("lose_tag", False):
    save()
    sys.exit(1)
  sys.exit(result.returncode)

if tool == "docker":
  selection = docker_selection()
  with (base / "docker-selections").open("a") as output:
    output.write(json.dumps(selection) + "\n")
  if arguments[:2] == ["buildx", "inspect"]:
    event("builder")
    if state.get("change_builder") and "login" in (base / "events").read_text().splitlines():
      print("Name: changed\nDriver: docker\n\nNodes:\nName: changed\nEndpoint: default\nStatus: running")
      sys.exit(0)
    print("Name: " + selection["builder"])
    print("Driver: " + state.get("driver", "docker"))
    print("\nNodes:\nName: fixture-node\nEndpoint: " + selection["context"] + "\nStatus: running")
    print("Platforms: " + ("linux/amd64" if state.get("unsupported") else "linux/amd64, linux/arm64"))
    if state.get("builder_flags"):
      print("BuildKit daemon flags: --config /unverifiable/buildkitd.toml")
  elif arguments[:2] == ["buildx", "version"]:
    print("fixture buildx v1")
  elif arguments[0] == "info":
    if arguments[-1] == "{{json .ClientInfo.Plugins}}":
      path = str(base / "bin/docker")
      if state.get("plugin_missing"):
        path = "/missing/docker-buildx"
      print(json.dumps([{"Name": "buildx", "Path": path}]))
    elif arguments[-1] == "{{json .RegistryConfig}}":
      print(json.dumps(state.get("registry_security", {"IndexConfigs": {"192.0.2.10": {"Secure": True}},
        "InsecureRegistryCIDRs": []})))
    elif arguments[-1] == "{{json .ID}}":
      print(json.dumps("fixture-daemon"))
    else:
      raise AssertionError("Unexpected info format")
  elif arguments[:2] == ["context", "show"]:
    print(selection["context"])
  elif arguments[:2] == ["context", "inspect"]:
    material = host_tls_material(os.environ) if selection["tls"] == "host-tls" else ["ca.pem"]
    print(json.dumps([{"Endpoints": {"docker": {"Host": selection["endpoint"], "SkipTLSVerify": False}},
      "TLSMaterial": {"docker": material} if selection["tls"] != "local" else {}}]))
  elif arguments[0] == "login":
    event("login")
    assert sys.stdin.read() == "SENTINEL_PRIVATE_TOKEN"
    config = json.loads((Path(os.environ["DOCKER_CONFIG"]) / "config.json").read_text())
    assert "credsStore" not in config and "credHelpers" not in config
    assert "SENTINEL_PRIVATE_TOKEN" not in json.dumps(config)
    assert "UNRELATED_AUTH_SENTINEL" not in json.dumps(config)
    if state.get("flip_current"):
      current = Path(os.environ["BUILDX_CONFIG"]) / "current"
      current.write_text(json.dumps({"Name": "foreign-builder"}))
    inject_input("login")
  elif arguments[:2] == ["buildx", "build"]:
    if state.get("expected_builder") and selection["builder"] != state["expected_builder"]:
      event("wrong-builder:build")
      sys.exit(1)
    event("build")
    if state.get("hang_build"):
      time.sleep(20)
    context = Path(arguments[-1])
    assert (context / "Dockerfile").is_file() and not (context / ".git").exists()
    assert (context / "apache-baikal.conf").is_file() and (context / "docker-entrypoint.sh").is_file()
    assert not (context / "ignored-secret").exists()
    labels = {arguments[i + 1].split("=", 1)[0]: arguments[i + 1].split("=", 1)[1]
              for i, arg in enumerate(arguments) if arg == "--label"}
    members = []
    for architecture in ("amd64", "arm64"):
      config = {"os": "linux", "architecture": architecture, "config": {"Labels": labels}}
      config_oid = store(config)
      manifest = {"schemaVersion": 2, "mediaType": "application/vnd.oci.image.manifest.v1+json",
                  "config": {"digest": config_oid}, "layers": []}
      oid = store(manifest)
      members.append({"digest": oid, "platform": {"os": "linux", "architecture": architecture}})
    index = {"schemaVersion": 2, "mediaType": "application/vnd.oci.image.index.v1+json", "manifests": members}
    oid = store(index)
    state["aliases"][arguments[arguments.index("--tag") + 1].rsplit(":", 1)[1]] = oid
    state["prepared"] = oid
    for member in members:
      package_version(member["digest"], member["digest"])
    package_version(arguments[arguments.index("--tag") + 1].rsplit(":", 1)[1], oid)
    package_fault("build")
    if state.get("change_latest_build"):
      state["aliases"]["latest"] = store({"foreign": True})
    Path(arguments[arguments.index("--metadata-file") + 1]).write_text(json.dumps({
      "containerimage.digest": "sha256:" + "0" * 64 if state.get("bad_metadata") else oid}))
    save()
    inject_input("build")
    if state.get("lose_build"):
      sys.exit(1)
  elif arguments[:3] == ["buildx", "imagetools", "create"]:
    if state.get("expected_builder") and selection["builder"] != state["expected_builder"]:
      event("wrong-builder:promote")
      sys.exit(1)
    event("promote")
    state["aliases"]["latest"] = arguments[-1].split("@", 1)[1]
    package_version("latest", state["aliases"]["latest"])
    package_fault("promote")
    if state.get("oversize_after_promotion"):
      state["oversized"] = True
    save()
    inject_input("promote")
    if state.pop("lose_promotion", False):
      save()
      sys.exit(1)
  else:
    raise AssertionError("Unexpected Docker operation")
  sys.exit(0)

assert tool == "curl"
assert arguments[0] == "-q" and "--location" not in arguments and "--insecure" not in arguments
auth = Path(arguments[arguments.index("--config") + 1])
assert auth.stat().st_mode & 0o077 == 0
url = urlsplit(arguments[-1])
method = arguments[arguments.index("--request") + 1]
route = unquote(url.path)
status, headers, body = 200, {}, None
event("http:" + method + ":" + route)
if route == "/api/v1/repos/fixtures/application":
  body = {"id": state.get("repository_id", 12), "full_name": "fixtures/application", "has_packages": True,
          "owner": {"id": 7, "login": "fixtures"}}
elif route == "/api/v1/packages/fixtures":
  page = int(parse_qs(url.query)["page"][0])
  body = [{k: v for k, v in value.items() if k != "files"} | {"repository": state.get("package_repository")}
          for value in state.get("package_versions", {}).values()] if page == 1 else []
elif route == "/api/v1/packages/fixtures/container/application/-/link/application":
  assert method == "POST" and "--data-binary" not in arguments
  event("package-link")
  if state.get("deny_package_link"):
    status, body = 403, {}
  else:
    assert state.get("package_versions") and state.get("package_repository") is None
    state["package_repository"] = {"id": 12, "full_name": "fixtures/application"}
    if state.get("package_content_drift"):
      next(iter(state["package_versions"].values()))["files"][0]["size"] += 1
    save()
    if state.get("lose_package_link"):
      sys.exit(7)
    status, body = 201, b""
  inject_input("link")
elif route.startswith("/api/v1/packages/fixtures/container/application/"):
  version = route.removeprefix("/api/v1/packages/fixtures/container/application/")
  files = version.endswith("/files")
  if files:
    version = version[:-6]
  value = state.get("package_versions", {}).get(version)
  if value is None:
    status, body = 404, {}
  elif files:
    body = value["files"]
  else:
    body = {k: v for k, v in value.items() if k != "files"} | {"repository": state.get("package_repository")}
elif route.endswith("/releases") and method == "POST":
  event("release-post")
  if state.get("fail_release"):
    sys.exit(7)
  payload = Path(arguments[arguments.index("--data-binary") + 1][1:])
  record = json.loads(payload.read_text()) | {"id": 1}
  state["releases"].append(record)
  save()
  body, status = record, 201
  if state.pop("lose_release", False):
    save()
    sys.exit(7)
elif route.endswith("/releases"):
  page = int(parse_qs(url.query)["page"][0])
  body = state["releases"] if page == 1 or state.get("repeat_pages") else []
  if state.get("null_inventory"):
    body = None
elif route.endswith("/tags"):
  page = int(parse_qs(url.query)["page"][0])
  refs = subprocess.check_output(["/usr/bin/git", "--git-dir", str(base / "remote.git"), "tag", "--list"], text=True)
  body = [{"name": name} for name in refs.splitlines()] if page == 1 else []
elif route.startswith("/v2/"):
  reference = route.rsplit("/", 1)[1]
  fault = None
  if reference == "latest" and "promote" in (base / "events").read_text().splitlines() and state.get("after_promotion"):
    state["after_promotion_reads"] = state.get("after_promotion_reads", 0) + 1
    if state["after_promotion_reads"] == 2:
      fault = state.pop("after_promotion")
      event("after-promotion-injected:" + fault)
      if fault == "predecessor":
        state["aliases"]["latest"] = state["predecessor"]
      elif fault == "missing":
        state["aliases"].pop("latest", None)
      elif fault == "foreign":
        state["aliases"]["latest"] = store({"foreign": True})
    save()
  if reference == "latest" and "tag-confirmed" in (base / "events").read_text().splitlines() and "promote" not in (base / "events").read_text().splitlines():
    state["promotion_reads"] = state.get("promotion_reads", 0) + 1
    if state["promotion_reads"] == 2 and state.get("promotion_read_fault"):
      fault = state.pop("promotion_read_fault")
      event("promotion-read-injected:" + fault)
      if fault == "foreign":
        state["aliases"]["latest"] = store({"foreign": True})
      elif fault == "prepared":
        state["aliases"]["latest"] = state["prepared"]
    save()
  if fault in ("transport", "timeout"):
    sys.exit(28 if fault == "timeout" else 7)
  if state.get("realm_foreign"):
    status, body = 401, {}
    headers["WWW-Authenticate"] = 'Bearer realm="https://foreign.invalid/token",service="test"'
  else:
    event("registry:" + reference)
    oid = reference if reference.startswith("sha256:") else state["aliases"].get(reference)
    if oid is None or oid not in state["objects"]:
      status, body = 404, {}
    else:
      body = json.loads(state["objects"][oid])
      headers["Docker-Content-Digest"] = oid
else:
  raise AssertionError("Unexpected fixture HTTP route")
if state.get("status"):
  status = state["status"]
data = body if isinstance(body, bytes) else encode(body)
if route.startswith("/v2/"):
  if fault == "overflow":
    data = b" " * 4194305
  elif fault == "malformed":
    data = b"{broken"
  elif fault == "null":
    data = b"null"
  elif fault in ("unauthorized", "server_error"):
    status = 401 if fault == "unauthorized" else 500
  if fault not in (None, "foreign", "prepared"):
    headers.pop("Docker-Content-Digest", None)
if state.get("oversized"):
  data = b" " * 4194305
if state.get("malformed"):
  data = b"{broken"
header_data = "HTTP/1.1 " + str(status) + " Fixture\r\n" + "".join(k + ": " + v + "\r\n" for k, v in headers.items()) + "\r\n"
with open(arguments[arguments.index("--dump-header") + 1], "wb") as output:
  output.write(header_data.encode())
with open(arguments[arguments.index("--output") + 1], "wb") as output:
  output.write(data)
print(status, end="")
