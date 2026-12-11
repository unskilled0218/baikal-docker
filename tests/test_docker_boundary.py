"""Pure security policy and native daemon-free plugin discovery regressions."""

import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tests.test_bash_release import helper_module
from tests.fixtures.certificates import create_certificates
from tests.fixtures.docker_selection import default_endpoint, host_tls_material, select_builder, select_context


def write_plugin(path, version):
  path.parent.mkdir(parents=True, exist_ok=True)
  metadata = {"SchemaVersion": "0.1.0", "Vendor": "Baikal test", "Version": version, "ShortDescription": "Discovery fixture"}
  path.write_text("#!/usr/bin/env python3\nimport sys\nif sys.argv[1:] == ['docker-cli-plugin-metadata']:\n  print(" + repr(json.dumps(metadata)) + ")\nelse:\n  print(" + repr(version) + ")\n")
  path.chmod(0o755)
  return path


class RegistrySecurityTests(unittest.TestCase):
  def setUp(self):
    self.data = helper_module()
    self.addresses = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.0.2.10", 0))]
    self.secure = {"IndexConfigs": {}, "InsecureRegistryCIDRs": ["127.0.0.0/8"]}

  def test_legacy_daemon_policy_preserves_insecure_and_unverifiable_refusals(self):
    with patch.object(self.data.socket, "getaddrinfo", return_value=self.addresses):
      self.data.registry_security(self.secure, "registry.test", "unix:///socket")
      for info, endpoint in (({}, "unix:///socket"),
          ({"IndexConfigs": {"registry.test": {"Secure": False}}, "InsecureRegistryCIDRs": []}, "unix:///socket"),
          ({"IndexConfigs": {}, "InsecureRegistryCIDRs": ["192.0.2.0/24"]}, "unix:///socket"),
          (self.secure, "tcp://remote:2376"),
          ({"IndexConfigs": {}, "InsecureRegistryCIDRs": ["not-a-cidr"]}, "unix:///socket")):
        with self.subTest(info=info, endpoint=endpoint), self.assertRaises(self.data.Refusal):
          self.data.registry_security(info, "registry.test", endpoint)

  def test_explicit_secure_remote_and_direct_ip_are_supported(self):
    with patch.object(self.data.socket, "getaddrinfo", return_value=self.addresses):
      secure = {"IndexConfigs": {"registry.test": {"Secure": True}}, "InsecureRegistryCIDRs": []}
      self.data.registry_security(secure, "registry.test", "tcp://remote:2376")
      self.data.registry_security(self.secure, "192.0.2.10", "tcp://remote:2376")

  def test_dns_failure_cannot_be_treated_as_secure(self):
    with patch.object(self.data.socket, "getaddrinfo", side_effect=OSError), self.assertRaises(self.data.Refusal):
      self.data.registry_security(self.secure, "registry.test", "unix:///socket")

  def test_independent_buildkit_and_overrides_are_refused_without_loaded_trust_evidence(self):
    for driver, extra in (("docker-container", ""), ("remote", ""), ("kubernetes", ""),
                          ("docker", "BuildKit daemon flags: --config /unknown\n")):
      text = f"Name: fixture\nDriver: {driver}\n\nNodes:\nName: node\nEndpoint: default\nStatus: running\nPlatforms: linux/amd64, linux/arm64\n{extra}"
      with self.subTest(driver=driver, extra=extra), patch.object(self.data, "command", return_value=text.encode()), self.assertRaises(self.data.Refusal):
        self.data.builder_evidence()

  def test_native_single_node_builder_has_explicit_identity(self):
    text = "Name: fixture\nDriver: docker\n\nNodes:\nName: node\nEndpoint: default\nStatus: running\nPlatforms: linux/amd64, linux/arm64\n"
    with patch.object(self.data, "command", return_value=text.encode()):
      self.assertEqual(self.data.builder_evidence("fixture"),
                       {"name": "fixture", "driver": "docker", "node": "node", "endpoint": "default"})
      with self.assertRaises(self.data.Refusal):
        self.data.builder_evidence("other")

  def test_changed_plugin_or_trust_evidence_refuses_before_version_probe(self):
    captured = {"builder": {"name": "selected"}, "plugin": {"path": "/captured/plugin", "digest": "original"},
                "trust": {"secure": True}}
    for change in ({"plugin": {"path": "/system/fallback", "digest": "original"}},
                   {"plugin": {"path": "/captured/plugin", "digest": "replacement"}},
                   {"trust": {"secure": False}}, {"engine": "replacement-daemon"}):
      with self.subTest(change=change), tempfile.TemporaryDirectory() as work:
        self.data.write(Path(work) / "docker-evidence.json", captured)
        with patch.object(self.data, "docker_evidence", return_value=captured | change), patch.object(self.data, "command") as command:
          with self.assertRaisesRegex(self.data.Refusal, "evidence changed"):
            self.data.docker_check("unused-root", work)
          command.assert_not_called()

  def test_plugin_inventory_is_authoritative_and_must_have_one_valid_absolute_path(self):
    for inventory in (None, {}, [], [{"Name": "buildx", "Path": "relative"}],
                      [{"Name": "buildx", "Path": "/absolute", "Err": "invalid plugin"}],
                      [{"Name": "buildx", "Path": "/a"}, {"Name": "buildx", "Path": "/b"}]):
      with self.subTest(inventory=inventory), patch.object(self.data, "command", return_value=json.dumps(inventory).encode()), self.assertRaises(self.data.Refusal):
        self.data.plugin_identity()


class NativePluginDiscoveryTests(unittest.TestCase):
  def setUp(self):
    if not shutil.which("docker"):
      self.skipTest("Real Docker CLI required; N2 remains unverified")
    self.data = helper_module()
    self.temporary = tempfile.TemporaryDirectory(prefix="baikal-native-", dir="/tmp/opencode" if Path("/tmp/opencode").exists() else None)
    self.addCleanup(self.temporary.cleanup)
    self.base = Path(self.temporary.name)
    self.original, self.private = self.base / "original", self.base / "private"
    self.original.mkdir()
    self.preferred = self.base / "preferred"
    self.preferred.mkdir()
    self.selected = self.plugin(self.preferred / "docker-buildx", "preferred")
    self.fallback = self.plugin(self.original / "cli-plugins/docker-buildx", "competing")
    (self.original / "config.json").write_text(json.dumps({"cliPluginsExtraDirs": [str(self.preferred)],
      "auths": {"foreign.invalid": {"auth": "PRIVATE_SENTINEL"}}, "credsStore": "must-not-run"}))
    environment = {key: value for key, value in os.environ.items() if key not in
                   ("DOCKER_CONTEXT", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH")}
    environment |= {"DOCKER_CONFIG": str(self.original), "DOCKER_HOST": "unix://" + str(self.base / "no-daemon.sock")}
    self.environment = patch.dict(os.environ, environment, clear=True)
    self.environment.start()
    self.addCleanup(self.environment.stop)

  def plugin(self, path, version):
    return write_plugin(path, version)

  def test_real_cli_preserves_selected_path_and_rejects_changed_or_fallback_identity(self):
    captured = self.data.plugin_identity()
    self.assertEqual(captured["path"], str(self.selected))
    self.data.isolate_docker(self.original, self.private, captured)
    self.assertNotIn("PRIVATE_SENTINEL", (self.private / "config.json").read_text())
    self.assertEqual(list((self.private / "cli-plugins").iterdir()), [self.private / "cli-plugins/docker-buildx"])
    os.environ["DOCKER_CONFIG"] = str(self.private)
    self.assertEqual(self.data.plugin_identity(), captured)
    result = subprocess.run(["docker", "buildx", "version"], capture_output=True, text=True, timeout=10)
    self.assertEqual(result.returncode, 0, result.stderr)
    self.assertEqual(result.stdout.strip(), "preferred")
    self.selected.write_text(self.selected.read_text() + "\n# replacement\n")
    self.assertNotEqual(self.data.plugin_identity(), captured, "Changed executable bytes must invalidate evidence")
    self.selected.unlink()
    try:
      fallback = self.data.plugin_identity()
    except self.data.Refusal:
      pass
    else:
      self.assertNotEqual(fallback, captured, "System fallback must not equal the captured plugin")

  def test_native_competing_original_config_plugin_is_not_implicitly_selected(self):
    first = self.data.plugin_identity()
    self.assertEqual(first["path"], str(self.selected))
    (self.original / "config.json").write_text("{}")
    second = self.data.plugin_identity()
    self.assertEqual(second["path"], str(self.fallback))
    self.assertNotEqual(first, second)


class DockerSelectorTests(unittest.TestCase):
  def test_explicit_builder_selectors_win_over_conflicting_environment_and_saved_state(self):
    environment = {"BUILDX_BUILDER": "from-environment"}
    current = {"Name": "from-state"}
    for arguments in (["buildx", "inspect", "explicit"],
                      ["buildx", "build", "--builder", "explicit", "."],
                      ["buildx", "build", "--builder=explicit", "."],
                      ["buildx", "imagetools", "create", "--builder", "explicit", "image@digest"],
                      ["buildx", "imagetools", "create", "--builder=explicit", "image@digest"]):
      with self.subTest(arguments=arguments):
        self.assertEqual(select_builder(arguments, environment, current), "explicit")
        unpinned = ["buildx", "inspect"] if arguments[1] == "inspect" else ["buildx", "build", "."]
        self.assertEqual(select_builder(unpinned, environment, current), "from-environment")
    self.assertEqual(select_builder(["buildx", "inspect"], {}, current), "from-state")
    self.assertEqual(select_builder(["buildx", "inspect"], {}, {}), "default")

  def test_ambiguous_or_malformed_explicit_selectors_are_not_silently_ignored(self):
    for arguments in (["buildx", "inspect", "one", "two"], ["buildx", "inspect", "--builder=one"],
                      ["buildx", "build", "--builder"], ["buildx", "build", "--builder="],
                      ["buildx", "build", "--builder", "--tag", "image"],
                      ["buildx", "build", "--builder=one", "--builder=two", "."]):
      with self.subTest(arguments=arguments), self.assertRaises(ValueError):
        select_builder(arguments, {}, {})


class NativeContextConformanceTests(unittest.TestCase):
  @classmethod
  def setUpClass(cls):
    if not shutil.which("docker"):
      raise unittest.SkipTest("Real Docker CLI required; context conformance remains unverified")
    cls.temporary = tempfile.TemporaryDirectory(prefix="baikal-context-certs-", dir="/tmp/opencode" if Path("/tmp/opencode").exists() else None)
    cls.addClassCleanup(cls.temporary.cleanup)
    cls.certificates = Path(cls.temporary.name)
    create_certificates(cls.certificates)

  def setUp(self):
    self.temporary = tempfile.TemporaryDirectory(prefix="baikal-context-", dir="/tmp/opencode" if Path("/tmp/opencode").exists() else None)
    self.addCleanup(self.temporary.cleanup)
    self.base = Path(self.temporary.name)
    self.original = self.base / "original"
    self.original.mkdir()
    (self.original / "config.json").write_text("{}")
    write_plugin(self.original / "cli-plugins/docker-buildx", "native-context-fixture")
    self.data = helper_module()
    environment = {key: value for key, value in os.environ.items() if not key.startswith(("DOCKER_", "BUILDX_"))}
    environment |= {"HOME": str(self.base), "DOCKER_CONFIG": str(self.original),
                    "DOCKER_HOST": "unix://" + str(self.base / "missing-host.sock")}
    selected = patch.dict(os.environ, environment, clear=True)
    selected.start()
    self.addCleanup(selected.stop)

  def native(self, *arguments):
    result = subprocess.run(["docker", *arguments], capture_output=True, text=True, timeout=10)
    self.assertEqual(result.returncode, 0, result.stderr)
    return result.stdout

  def assert_isolation_matches_native_and_fixture(self, name, expected_endpoint, expected_material=()):
    configuration = json.loads((self.original / "config.json").read_text())
    context = select_context(os.environ, configuration)
    if context == "default":
      self.assertEqual(default_endpoint(os.environ), expected_endpoint)
    before = json.loads(self.native("context", "inspect", context))[0]
    self.assertEqual(before["Endpoints"]["docker"]["Host"], expected_endpoint)
    self.assertEqual(sorted(before["TLSMaterial"].get("docker", [])), sorted(expected_material))
    if context == "default" and os.environ.get("DOCKER_TLS_VERIFY"):
      self.assertEqual(sorted(before["TLSMaterial"]["docker"]), sorted(host_tls_material(os.environ)))
    self.assertEqual(self.data.connection(), (context, expected_endpoint))
    plugin = self.data.plugin_identity()
    private = self.base / ("private-" + name)
    self.data.isolate_docker(self.original, private, plugin)
    original_context = os.environ.get("DOCKER_CONTEXT")
    os.environ["DOCKER_CONFIG"] = str(private)
    if context != "default" or original_context:
      os.environ["DOCKER_CONTEXT"] = context
    else:
      os.environ.pop("DOCKER_CONTEXT", None)
    after = json.loads(self.native("context", "inspect", context))[0]
    self.assertEqual(after["Endpoints"], before["Endpoints"])
    for key in after["TLSMaterial"] | before["TLSMaterial"]:
      self.assertEqual(sorted(after["TLSMaterial"].get(key, [])), sorted(before["TLSMaterial"].get(key, [])))
    self.assertEqual(self.data.connection(), (context, expected_endpoint))

  def test_default_context_host_routing_survives_isolation_without_daemon_access(self):
    for name, explicit in (("unset", None), ("empty", ""), ("explicit", "default")):
      with self.subTest(context=name):
        os.environ["DOCKER_CONFIG"] = str(self.original)
        if explicit is None:
          os.environ.pop("DOCKER_CONTEXT", None)
        else:
          os.environ["DOCKER_CONTEXT"] = explicit
        self.assert_isolation_matches_native_and_fixture(name, os.environ["DOCKER_HOST"])

  def test_explicit_default_tcp_tls_material_survives_isolation_without_handshake(self):
    os.environ |= {"DOCKER_CONTEXT": "default", "DOCKER_HOST": "tcp://127.0.0.1:9",
                   "DOCKER_TLS_VERIFY": "1", "DOCKER_CERT_PATH": str(self.certificates)}
    self.assert_isolation_matches_native_and_fixture("tcp", "tcp://127.0.0.1:9", ("ca.pem", "cert.pem", "key.pem"))

  def test_host_precedence_over_environment_named_context_matches_native(self):
    named = "unix://" + str(self.base / "named-missing.sock")
    self.native("context", "create", "fixture-context", "--docker", "host=" + named)
    os.environ["DOCKER_CONTEXT"] = "fixture-context"
    # An explicit CLI flag wins, but production uses environment/context selection.
    self.assertEqual(self.native("--context", "fixture-context", "context", "show").strip(), "fixture-context")
    self.assert_isolation_matches_native_and_fixture("host-priority", os.environ["DOCKER_HOST"])

  def test_environment_named_context_without_host_survives_isolation(self):
    named = "unix://" + str(self.base / "named-missing.sock")
    self.native("context", "create", "fixture-context", "--docker", "host=" + named)
    os.environ["DOCKER_CONTEXT"] = "fixture-context"
    os.environ.pop("DOCKER_HOST")
    self.assert_isolation_matches_native_and_fixture("named", named)

  def test_config_selected_named_context_is_preserved_without_an_explicit_environment_context(self):
    named = "unix://" + str(self.base / "config-missing.sock")
    self.native("context", "create", "fixture-context", "--docker", "host=" + named)
    self.native("context", "use", "fixture-context")
    os.environ.pop("DOCKER_HOST")
    self.assert_isolation_matches_native_and_fixture("configured", named)
