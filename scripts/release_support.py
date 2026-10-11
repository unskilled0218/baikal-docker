"""Private subprocess diagnostics and portable Docker archive validation."""

import gzip
import hashlib
import json
from pathlib import PurePosixPath
import re
import subprocess
import tarfile
import tempfile


SECRETS = set()
DIGEST = r"sha256:[0-9a-f]{64}"


class ReleaseError(Exception):
  pass


def sanitized(text):
  for secret in sorted(SECRETS, key=len, reverse=True):
    if secret:
      text = text.replace(secret, "[redacted]")
  text = re.sub(r"((?:https?|ssh|tcp)://)[^/@\s]+:[^/@\s]+@", r"\1[redacted]@", text)
  text = re.sub(r"(?i)((?:proxy-)?authorization\s*:)[^\n]+", r"\1 [redacted]", text)
  text = re.sub(r'(?i)("(?:auth|password|token|access_token|refresh_token|identitytoken)"\s*:\s*)"[^"]*"',
                r'\1"[redacted]"', text)
  return re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", text)


class CommandError(ReleaseError):
  def __init__(self, args, code, diagnostic):
    self.code = code
    self.diagnostic = sanitized(diagnostic)
    operation = " ".join(args[:2]) if len(args) > 1 else args[0]
    if args[0] == "curl":
      categories = {6: "DNS resolution", 7: "connection", 28: "timeout",
                    35: "TLS handshake", 51: "TLS hostname", 60: "TLS certificate"}
      operation += " " + categories.get(code, "transport")
      diagnostic = ""
    else:
      diagnostic = self.diagnostic[-2000:].strip()
    super().__init__(f"{operation} failed (exit {code})." +
                     (" " + diagnostic if diagnostic else ""))


def run(args, *, cwd, env=None, input_text=None, capture=True, progress=None, progress_interval=15):
  # Build logs go to disk, not unbounded PIPE buffers. Only a bounded tail survives errors.
  with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
    with subprocess.Popen(args, cwd=cwd, env=env,
                          stdin=subprocess.PIPE if input_text is not None else None,
                          stdout=output, stderr=errors) as result:
      data = input_text.encode() if input_text is not None else None
      try:
        while True:
          try:
            result.communicate(input=data, timeout=progress_interval if progress else None)
            break
          except subprocess.TimeoutExpired:
            data = None
            progress()
      except BaseException:
        result.kill()
        result.wait()
        raise
    if result.returncode:
      errors.seek(max(0, errors.tell() - 8192))
      raise CommandError(args, result.returncode, errors.read().decode("utf-8", "replace"))
    if not capture:
      return ""
    if output.tell() > 16 * 1024 * 1024:
      raise ReleaseError("Command metadata exceeds the 16 MiB limit.")
    output.seek(0)
    return output.read().decode("utf-8").strip()


def digest_file(path):
  with open(path, "rb") as stream:
    return hashlib.file_digest(stream, "sha256").hexdigest()


def valid_digest(value):
  if not isinstance(value, str) or not re.fullmatch(DIGEST, value):
    raise ReleaseError("Invalid immutable digest in tool metadata.")
  return value


def json_metadata(path):
  if path.stat().st_size > 16 * 1024 * 1024:
    raise ReleaseError("API metadata exceeds the 16 MiB limit.")
  return json.loads(path.read_text())


def validate_archive(path, reference, architecture, labels):
  """Read without extracting paths; bind the runnable configuration to saved bytes."""
  with tarfile.open(path, "r:*") as archive:
    def member(name):
      if not isinstance(name, str) or PurePosixPath(name).is_absolute() or ".." in PurePosixPath(name).parts:
        raise ReleaseError("Unsafe member reference in Docker archive.")
      try:
        item = archive.getmember(name)
      except KeyError:
        raise ReleaseError("Docker archive is missing a referenced member.") from None
      if not item.isfile():
        raise ReleaseError("Docker archive references a non-file member.")
      return item

    def metadata(name):
      item = member(name)
      if item.size > 1024 * 1024:
        raise ReleaseError("Docker archive configuration exceeds 1 MiB.")
      return archive.extractfile(item).read()

    manifests = json.loads(metadata("manifest.json"))
    if not isinstance(manifests, list) or len(manifests) != 1:
      raise ReleaseError("Docker archive must contain one runnable image.")
    manifest = manifests[0]
    if manifest.get("RepoTags") != [reference]:
      raise ReleaseError("Docker archive saved reference does not match the build.")
    configuration = metadata(manifest["Config"])
    config = json.loads(configuration)
    if config.get("os") != "linux" or config.get("architecture") != architecture:
      raise ReleaseError("Docker archive platform does not match the build.")
    if any(config.get("config", {}).get("Labels", {}).get(key) != value for key, value in labels.items()):
      raise ReleaseError("Docker archive provenance does not match the build.")
    layers = manifest.get("Layers")
    if not isinstance(layers, list) or not layers or len(layers) != len(config.get("rootfs", {}).get("diff_ids", [])):
      raise ReleaseError("Docker archive layer metadata is incomplete.")
    content_digests = {}
    for name in set([manifest["Config"], *layers]):
      item = member(name)
      content_address = re.fullmatch(r"blobs/sha256/([0-9a-f]{64})|([0-9a-f]{64})\.json", name)
      with archive.extractfile(item) as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
      content_digests[name] = digest
      if content_address and digest != (content_address[1] or content_address[2]):
        raise ReleaseError("Docker archive content-addressed member is corrupt.")
    for name, expected in zip(layers, config["rootfs"]["diff_ids"]):
      valid_digest(expected)
      with archive.extractfile(member(name)) as stream:
        magic = stream.read(4)
        stream.seek(0)
        if magic[:2] == b"\x1f\x8b":
          with gzip.GzipFile(fileobj=stream) as decoded:
            digest = hashlib.file_digest(decoded, "sha256").hexdigest()
        elif magic == b"\x28\xb5\x2f\xfd":
          raise ReleaseError("Zstd-compressed saved layers are unsupported; use raw or gzip layers.")
        else:
          digest = content_digests[name]
      if "sha256:" + digest != expected:
        raise ReleaseError("Docker archive layer bytes do not match the configuration rootfs digest.")
    return "sha256:" + hashlib.sha256(configuration).hexdigest()
