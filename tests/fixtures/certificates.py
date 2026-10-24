"""Disposable PEM material shared by native metadata and local HTTPS tests."""

import shutil
import subprocess
import unittest


def create_certificates(directory):
  if not shutil.which("openssl"):
    raise unittest.SkipTest("OpenSSL required for disposable certificate tests")

  def openssl(*arguments):
    subprocess.run(["openssl", *arguments], check=True, capture_output=True, timeout=20)

  openssl("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj", "/CN=Fixture CA",
          "-keyout", str(directory / "ca.key"), "-out", str(directory / "ca.pem"))
  for name, host in (("server", "localhost"), ("wrong", "wrong.invalid")):
    openssl("req", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=" + host,
            "-keyout", str(directory / (name + ".key")), "-out", str(directory / (name + ".csr")))
    (directory / (name + ".ext")).write_text("subjectAltName=DNS:" + host + "\nextendedKeyUsage=serverAuth,clientAuth\n")
    openssl("x509", "-req", "-in", str(directory / (name + ".csr")), "-CA", str(directory / "ca.pem"),
            "-CAkey", str(directory / "ca.key"), "-CAcreateserial", "-days", "1",
            "-extfile", str(directory / (name + ".ext")), "-out", str(directory / (name + ".pem")))
  shutil.copyfile(directory / "server.pem", directory / "cert.pem")
  shutil.copyfile(directory / "server.key", directory / "key.pem")
