"""Real curl trust and redirect checks against disposable local HTTPS endpoints."""

import http.server
import os
from pathlib import Path
import shutil
import ssl
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

from tests.test_bash_release import helper_module


class ReleaseHTTPSTests(unittest.TestCase):
  @classmethod
  def setUpClass(cls):
    for tool in ("openssl", "curl"):
      if not shutil.which(tool):
        raise unittest.SkipTest("Real HTTPS checks require " + tool)
    cls.temporary = tempfile.TemporaryDirectory(prefix="baikal-https-", dir="/tmp/opencode" if Path("/tmp/opencode").exists() else None)
    cls.base = Path(cls.temporary.name)
    def openssl(*args):
      subprocess.run(["openssl", *args], check=True, capture_output=True, timeout=20)
    openssl("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj", "/CN=Fixture CA",
            "-keyout", str(cls.base / "ca.key"), "-out", str(cls.base / "ca.pem"))
    for name, host in (("server", "localhost"), ("wrong", "wrong.invalid")):
      openssl("req", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=" + host,
              "-keyout", str(cls.base / (name + ".key")), "-out", str(cls.base / (name + ".csr")))
      (cls.base / (name + ".ext")).write_text("subjectAltName=DNS:" + host + "\nextendedKeyUsage=serverAuth\n")
      openssl("x509", "-req", "-in", str(cls.base / (name + ".csr")), "-CA", str(cls.base / "ca.pem"),
              "-CAkey", str(cls.base / "ca.key"), "-CAcreateserial", "-days", "1",
              "-extfile", str(cls.base / (name + ".ext")), "-out", str(cls.base / (name + ".pem")))

  @classmethod
  def tearDownClass(cls):
    cls.temporary.cleanup()

  def setUp(self):
    self.data = helper_module()
    temporary = tempfile.TemporaryDirectory(dir=self.base)
    self.addCleanup(temporary.cleanup)
    self.work = Path(temporary.name)
    (self.work / "api.curl").write_text('header = "Authorization: token HTTPS_SENTINEL"\n')
    (self.work / "api.curl").chmod(0o600)
    (self.work / ".curlrc").write_text("insecure\nlocation\n")
    environment = {"HOME": str(self.work), "CURL_HOME": str(self.work), "NO_PROXY": "localhost", "no_proxy": "localhost"}
    self.patch = patch.dict(os.environ, environment)
    self.patch.start()
    self.addCleanup(self.patch.stop)
    self.requests = []

  def server(self, certificate="server", redirect=False):
    requests = self.requests
    class Handler(http.server.BaseHTTPRequestHandler):
      def log_message(self, *_):
        pass

      def do_GET(self):
        requests.append(self.path)
        self.send_response(302 if redirect else 200)
        if redirect:
          self.send_header("Location", "/must-not-follow")
        self.end_headers()
        self.wfile.write(b"{}")
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(self.base / (certificate + ".pem"), self.base / (certificate + ".key"))
    server.socket = context.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    def cleanup():
      server.shutdown()
      thread.join(timeout=5)
      server.server_close()
    self.addCleanup(cleanup)
    return "https://localhost:" + str(server.server_port) + "/fixture"

  def test_trusted_certificate_succeeds_using_real_curl(self):
    os.environ["CURL_CA_BUNDLE"] = str(self.base / "ca.pem")
    status, _, body = self.data.http(self.work, "GET", self.server())
    self.assertEqual((status, body), (200, b"{}"))
    self.assertEqual(self.requests, ["/fixture"])

  def test_untrusted_certificate_is_not_overridden_by_hostile_curlrc(self):
    for name in ("CURL_CA_BUNDLE", "SSL_CERT_FILE", "SSL_CERT_DIR"):
      os.environ.pop(name, None)
    with self.assertRaises(self.data.CommandFailed):
      self.data.http(self.work, "GET", self.server())
    self.assertEqual(self.requests, [])

  def test_wrong_hostname_is_rejected_even_with_trusted_ca(self):
    os.environ["CURL_CA_BUNDLE"] = str(self.base / "ca.pem")
    with self.assertRaises(self.data.CommandFailed):
      self.data.http(self.work, "GET", self.server("wrong"))
    self.assertEqual(self.requests, [])

  def test_authenticated_redirect_is_not_followed(self):
    os.environ["CURL_CA_BUNDLE"] = str(self.base / "ca.pem")
    with self.assertRaises(self.data.Refusal):
      self.data.http(self.work, "GET", self.server(redirect=True))
    self.assertEqual(self.requests, ["/fixture"])
