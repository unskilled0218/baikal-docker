"""Package policy tests with real parsing/source checks and a bounded HTTP seam."""

import copy
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, unquote, urlsplit

from tests.test_bash_release import ROOT, helper_module


class PackageAssociationTests(unittest.TestCase):
  @classmethod
  def setUpClass(cls):
    cls.temporary = tempfile.TemporaryDirectory(prefix="package-policy-", dir="/tmp/opencode")
    cls.addClassCleanup(cls.temporary.cleanup)
    cls.base = Path(cls.temporary.name)
    cls.root = cls.base / "project"
    (cls.root / "scripts").mkdir(parents=True)
    for name in ("release.sh", "release-common.sh", "release-data.py", "release.json"):
      shutil.copyfile(ROOT / "scripts" / name, cls.root / "scripts" / name)
    for name in ("Dockerfile", ".dockerignore", ".gitignore", "VERSION"):
      shutil.copyfile(ROOT / name, cls.root / name)
    version = (cls.root / "VERSION").read_text().strip()
    (cls.root / "notes.md").write_text("# Release v" + version + "\n\nFixture notes.\n")
    config = json.loads((cls.root / "scripts/release.json").read_text()) | {
      "gitea": "https://registry.invalid:8443", "repository": "team/source",
      "image": "registry.invalid:8443/team/package", "notes": "notes.md"}
    (cls.root / "scripts/release.json").write_text(json.dumps(config))
    def git(*args):
      return subprocess.check_output(["git", "-C", str(cls.root), *args], stderr=subprocess.DEVNULL).decode().strip()
    git("init", "--quiet", "--initial-branch=main")
    git("config", "user.name", "Fixture")
    git("config", "user.email", "fixture@localhost")
    git("remote", "add", "origin", config["gitea"] + "/team/source.git")
    git("add", ".")
    git("commit", "--quiet", "-m", "Fixture source")
    cls.commit = git("rev-parse", "HEAD")

  def setUp(self):
    self.data = helper_module()
    temporary = tempfile.TemporaryDirectory(dir=self.base)
    self.addCleanup(temporary.cleanup)
    self.work = Path(temporary.name)
    self.config = self.data.settings(self.root, self.commit)
    self.target = {"id": 19, "full_name": "team/source", "owner": {"id": 7, "login": "team"}, "has_packages": True}
    self.versions = [{"id": index, "name": "package", "type": "container", "version": name,
      "created_at": "2026-10-24T00:00:00Z", "owner": {"id": 7, "login": "team"}, "repository": None}
      for index, name in ((41, "sha256:" + "1" * 64), (42, "latest"))]
    self.files = [{"id": 101, "name": "manifest.json", "size": 12, "sha256": "2" * 64}]
    self.calls, self.overrides = [], {}
    self.repeat, self.post_status, self.post_body, self.post_loss, self.accept = False, 201, b"", False, True
    self.on_get = lambda route: None
    self.on_post = lambda: None
    self.raw_bytes = 0
    self.http = patch.object(self.data, "http", side_effect=self.reply)
    self.http.start()
    self.addCleanup(self.http.stop)
    self.data.package_check(self.work, self.config, "fresh", initial=True)
    self.calls.clear()

  def reply(self, work, method, url, **kwargs):
    self.assertEqual(urlsplit(url).netloc, "registry.invalid:8443")
    self.assertEqual(urlsplit(url).scheme, "https")
    self.calls.append((method, url))
    route = urlsplit(url).path
    if method == "POST":
      self.assertEqual(route, "/api/v1/packages/team/container/package/-/link/source")
      self.assertNotIn("payload", kwargs)
      if self.accept:
        for value in self.versions:
          value["repository"] = copy.deepcopy(self.target)
      self.on_post()
      if self.post_loss:
        raise self.data.CommandFailed("Simulated transport loss")
      return self.post_status, {}, self.post_body
    self.on_get(route)
    if route in self.overrides:
      status, raw = self.overrides[route]
      self.raw_bytes += len(raw)
      return status, {}, raw
    if route == "/api/v1/repos/team/source":
      value = self.target
    elif route == "/api/v1/packages/team":
      query = parse_qs(urlsplit(url).query)
      self.assertEqual(query["q"], ["package"])
      value = self.versions if query["page"] == ["1"] or self.repeat else []
    elif route.endswith("/files"):
      value = self.files
    else:
      name = unquote(route.rsplit("/", 1)[-1])
      value = next(item for item in self.versions if item["version"] == name)
    raw = self.data.canonical(value)
    self.raw_bytes += len(raw)
    return 200, {}, raw

  def inspect(self, content=False):
    return self.data.PackageInspection(self.work, self.config).inspect(content=content)

  def ensure(self):
    return self.data.ensure_package(self.root, self.work, self.commit, self.config)

  def posts(self):
    return [url for method, url in self.calls if method != "GET"]

  def test_target_uses_distinct_package_repository_names_and_encodes_version(self):
    evidence = self.inspect(content=True)
    self.assertEqual(evidence["state"], "unassociated")
    self.assertEqual(evidence["target"]["id"], 19)
    self.assertTrue(any("sha256%3A" in url for _, url in self.calls))
    self.assertEqual(self.ensure()["writes"], 1)
    self.assertEqual(len(self.posts()), 1)

  def test_correct_association_is_zero_write(self):
    for item in self.versions:
      item["repository"] = self.target
    self.assertEqual(self.ensure()["writes"], 0)
    self.assertEqual(self.posts(), [])

  def test_absence_is_allowed_only_before_preparation(self):
    self.versions = []
    self.assertEqual(self.data.package_check(self.work, self.config, "fresh")["state"], "absent")
    for mode in ("present", "linked"):
      with self.subTest(mode=mode), self.assertRaises(self.data.Refusal):
        self.data.package_check(self.work, self.config, mode)
    with self.assertRaises(self.data.Refusal):
      self.ensure()
    self.assertEqual(self.posts(), [])

  def test_foreign_same_name_or_same_id_never_authorizes_write(self):
    for repo in ({"id": 20, "full_name": "team/source"}, {"id": 19, "full_name": "team/foreign"}):
      self.versions[0]["repository"] = repo
      with self.subTest(repo=repo), self.assertRaises(self.data.Refusal):
        self.ensure()
    self.assertEqual(self.posts(), [])

  def test_missing_or_inconsistent_association_refuses(self):
    self.versions[0].pop("repository")
    with self.assertRaises(self.data.Refusal):
      self.ensure()
    self.versions[0]["repository"] = self.target
    with self.assertRaises(self.data.Refusal):
      self.ensure()
    self.assertEqual(self.posts(), [])

  def test_owner_and_candidate_fields_cannot_be_filtered_into_absence(self):
    original = copy.deepcopy(self.versions[0])
    for bad in ({"owner": {"id": 8, "login": "team"}}, {"owner": {"id": 7, "login": "other"}}, {"name": None}, {"id": True}, {"version": ".."}):
      self.versions[0] = original | bad
      with self.subTest(bad=bad), self.assertRaises(self.data.Refusal):
        self.inspect()
    self.assertEqual(self.posts(), [])

  def test_substring_matches_do_not_become_target_versions(self):
    self.versions[0]["name"] = "package-extra"
    self.assertEqual(len(self.inspect()["versions"]), 1)
    self.assertEqual(self.posts(), [])

  def test_denied_malformed_null_and_overflow_reads_refuse(self):
    for status, raw in ((401, b"{}"), (403, b"{}"), (404, b"{}"), (500, b"{}"), (200, b"null"), (200, b"{broken"), (200, b" " * (self.data.API_LIMIT + 1))):
      self.overrides["/api/v1/packages/team"] = status, raw
      with self.subTest(status=status, size=len(raw)), self.assertRaises((self.data.Refusal, ValueError)):
        self.inspect()
    self.assertEqual(self.posts(), [])

  def test_repeated_or_incomplete_pagination_refuses(self):
    self.repeat = True
    with self.assertRaises(self.data.Refusal):
      self.inspect()
    self.repeat = False
    with patch.object(self.data, "PAGE_LIMIT", 1), self.assertRaises(self.data.Refusal):
      self.inspect()
    with patch.object(self.data, "PAGE_LIMIT", 2):
      self.assertEqual(self.inspect()["state"], "unassociated")
    self.assertEqual(self.posts(), [])

  def test_duplicate_version_and_file_identities_refuse(self):
    first = copy.deepcopy(self.versions[0])
    second = copy.deepcopy(self.versions[1])
    for duplicate in (first | {"version": "other"}, first | {"id": 99}):
      self.versions[1] = duplicate
      with self.assertRaises(self.data.Refusal):
        self.inspect()
    self.versions[1] = second
    for duplicate in (self.files[0], self.files[0] | {"id": 102}):
      self.files.append(duplicate)
      with self.assertRaises(self.data.Refusal):
        self.inspect(content=True)
      self.files.pop()
    self.assertEqual(self.posts(), [])

  def test_detail_and_file_evidence_must_be_complete(self):
    route = "/api/v1/packages/team/container/package/latest"
    self.overrides[route] = 200, self.data.canonical(self.versions[1] | {"id": 99})
    with self.assertRaises(self.data.Refusal):
      self.ensure()
    self.overrides.clear()
    original = copy.deepcopy(self.files)
    for files in ([], [original[0] | {"sha256": "bad"}], [original[0] | {"size": -1}]):
      self.files = files
      with self.assertRaises(self.data.Refusal):
        self.ensure()
    self.assertEqual(self.posts(), [])

  def test_detail_file_records_and_bytes_share_budget(self):
    self.raw_bytes = 0
    self.inspect(content=True)
    size = self.raw_bytes
    with patch.object(self.data, "INVENTORY_LIMIT", size), patch.object(self.data, "ITEM_LIMIT", 6):
      self.inspect(content=True)
    for constant, limit in (("ITEM_LIMIT", 5), ("INVENTORY_LIMIT", size - 1)):
      with patch.object(self.data, constant, limit), self.assertRaises(self.data.Refusal):
        self.inspect(content=True)
    self.assertEqual(self.posts(), [])

  def test_timeout_before_or_during_pass_refuses(self):
    with patch.object(self.data.time, "monotonic", side_effect=[0, 601]), self.assertRaises(self.data.Refusal):
      self.inspect()
    with patch.object(self.data.time, "monotonic", side_effect=[0, 0, 601]), self.assertRaises(self.data.Refusal):
      self.inspect()
    self.assertEqual(self.posts(), [])

  def test_empty_201_is_verified_and_second_ensure_is_noop(self):
    self.assertEqual(self.ensure()["state"], "linked and verified")
    self.ensure()
    self.assertEqual(len(self.posts()), 1)
    self.assertTrue(all(item["repository"]["id"] == 19 for item in self.versions))

  def test_accepted_lost_response_reconciles_once(self):
    self.post_loss = True
    self.assertEqual(self.ensure()["state"], "linked; lost response reconciled")
    self.assertEqual(len(self.posts()), 1)

  def test_unaccepted_lost_response_never_retries(self):
    self.post_loss, self.accept = True, False
    with self.assertRaises(self.data.Refusal):
      self.ensure()
    self.assertEqual(len(self.posts()), 1)
    self.assertFalse((self.work / "package-result.json").exists())

  def test_unexpected_status_or_body_never_claims_success(self):
    for status, body in ((200, b""), (201, b"null"), (403, b"{}")):
      for value in self.versions:
        value["repository"] = None
      self.post_status, self.post_body = status, body
      self.calls.clear()
      with self.subTest(status=status, body=body), self.assertRaises(self.data.Refusal):
        self.ensure()
      self.assertEqual(len(self.posts()), 1)
      self.assertFalse((self.work / "package-result.json").exists())

  def test_content_or_version_change_after_link_refuses_without_rollback(self):
    for field in ("sha256", "size", "version"):
      self.calls.clear()
      for item in self.versions:
        item["repository"] = None
      original_versions, original_files = copy.deepcopy(self.versions), copy.deepcopy(self.files)
      def change():
        if field == "version":
          self.versions[1]["version"] = "changed"
        else:
          self.files[0][field] = "3" * 64 if field == "sha256" else 13
      self.on_post = change
      with self.subTest(field=field), self.assertRaises(self.data.Refusal):
        self.ensure()
      self.assertEqual(len(self.posts()), 1)
      self.assertTrue(all(item["repository"] is not None for item in self.versions))
      self.versions, self.files = original_versions, original_files

  def test_changed_target_before_link_refuses(self):
    self.target["id"] = 20
    with self.assertRaises(self.data.Refusal):
      self.ensure()
    self.assertEqual(self.posts(), [])

  def test_association_change_during_immediate_recheck_refuses(self):
    reads = 0
    def change(route):
      nonlocal reads
      if route == "/api/v1/repos/team/source":
        reads += 1
        if reads == 3:
          self.versions[0]["repository"] = self.target
    self.on_get = change
    with self.assertRaises(self.data.Refusal):
      self.ensure()
    self.assertEqual(self.posts(), [])

  def test_later_missing_association_does_not_allow_second_link(self):
    self.ensure()
    for item in self.versions:
      item["repository"] = None
    with self.assertRaises(self.data.Refusal):
      self.ensure()
    self.assertEqual(len(self.posts()), 1)

  def test_source_change_blocks_link_with_real_committed_source_check(self):
    path = self.root / "notes.md"
    original = path.read_bytes()
    def change(route):
      if route.endswith("/files"):
        path.write_bytes(original + b"Unexpected local edit.\n")
    self.on_get = change
    try:
      with self.assertRaises(self.data.Refusal):
        self.ensure()
      self.assertEqual(self.posts(), [])
    finally:
      path.write_bytes(original)

  def test_foreign_origin_and_non_api_routes_refuse(self):
    for config in (self.config | {"gitea": "https://foreign.invalid"}, self.config | {"gitea": "http://registry.invalid:8443"}):
      with self.assertRaises(self.data.Refusal):
        self.data.PackageInspection(self.work, config)
    with self.assertRaises(self.data.Refusal):
      self.data.PackageInspection(self.work, self.config).get("https://foreign.invalid/api/v1/packages/team")
    self.assertEqual(self.posts(), [])
