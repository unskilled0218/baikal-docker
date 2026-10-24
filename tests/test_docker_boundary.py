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
    path.parent.mkdir(parents=True, exist_ok=True)
    metadata = {"SchemaVersion": "0.1.0", "Vendor": "Baikal test", "Version": version, "ShortDescription": "Discovery fixture"}
    path.write_text("#!/usr/bin/env python3\nimport sys\nif sys.argv[1:] == ['docker-cli-plugin-metadata']:\n  print(" + repr(json.dumps(metadata)) + ")\nelse:\n  print(" + repr(version) + ")\n")
    path.chmod(0o755)
    return path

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
