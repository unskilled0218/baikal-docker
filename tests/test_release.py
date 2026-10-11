"""Disposable end-to-end release checks using real Git, curl, and TLS."""

import http.server
import importlib.util
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import unittest


ROOT = Path(__file__).resolve().parents[1]
IMAGE_ID = "sha256:" + "a" * 64
TOKEN = "fixture-private-token"


def command(*args, cwd=None, env=None):
  return subprocess.check_output(args, cwd=cwd, env=env, stderr=subprocess.PIPE, text=True).strip()


FAKE_DOCKER = r'''#!/usr/bin/env python3
import base64, hashlib, io, json, os, pathlib, sys, tarfile
from urllib.parse import urlsplit
args = sys.argv[1:]
root = pathlib.Path(os.environ['HOME'])
settings = json.loads((root / 'settings.json').read_text())
store = root / 'images.json'
images = json.loads(store.read_text()) if store.exists() else {}
def record(event, **extra):
  with (root / 'events').open('a') as out:
    out.write(json.dumps(dict(event=event, args=args, environment=dict(os.environ), **extra)) + '\n')
def digest(data):
  return 'sha256:' + hashlib.sha256(data).hexdigest()
def manifest(image):
  return {'schemaVersion': 2, 'mediaType': 'application/vnd.oci.image.manifest.v1+json',
          'config': {'digest': image['config_digest'], 'size': len(image['config'])}, 'layers': []}
def descriptor(image):
  raw = json.dumps(manifest(image)).encode()
  return {'digest': digest(raw), 'platform': {'os': 'linux', 'architecture': image['architecture']}}
if args[:2] == ['compose', 'version'] or args[:2] == ['buildx', 'version']:
  record('docker-preflight')
elif args[:2] == ['buildx', 'inspect']:
  print('Name: fixture\nPlatforms: linux/amd64' + ('' if settings.get('missing_platform') else ', linux/arm64'))
elif args[0] == 'info':
  security = settings.get('security', {'IndexConfigs': {}, 'InsecureRegistryCIDRs': []})
  print(json.dumps({'Architecture': 'x86_64', 'RegistryConfig': security}))
elif args[:2] == ['context', 'inspect']:
  print(json.dumps([{'Name': 'default', 'Endpoints': {'docker': {'Host': settings.get('endpoint', 'unix:///fixture.sock')}}}]))
elif args[0] == 'login':
  record('login')
  assert sys.stdin.read() == 'fixture-private-token\n'
  path = pathlib.Path(os.environ['DOCKER_CONFIG']) / 'config.json'
  value = json.loads(path.read_text())
  assert 'credsStore' not in value and value['auths'] == {args[1]: {}}
  value['auths'] = {args[1]: {'auth': base64.b64encode(b'fixture-user:fixture-private-token').decode()}}
  path.write_text(json.dumps(value))
  if settings.get('login_fail'): sys.exit(1)
elif args[0] == 'compose' and 'config' in args:
  path = pathlib.Path(args[args.index('-f') + 1])
  assert path.name == 'docker-compose.yml'
  assert args[args.index('--env-file') + 1] == '/dev/null'
  record('config', source=(path.parent / 'marker').read_text())
  if settings.get('mutate_source'):
    (pathlib.Path(settings['repo']) / 'marker').write_text('changed later')
  print(json.dumps({'services': {'baikal': {'image': 'baikal-local:0.12.1',
    'build': {'context': str(path.parent), 'args': {'BAIKAL_VERSION': '0.12.1', 'BAIKAL_SHA256': 'fixture'}}}}}))
elif args[0] == 'compose' and 'build' in args:
  config = json.loads(pathlib.Path(args[args.index('-f') + 1]).read_text())
  service = config['services']['baikal']
  arch = service['platform'].split('/')[1]
  assert service['build']['platforms'] == ['linux/' + arch]
  assert args[args.index('--builder') + 1] == 'fixture'
  record('build', architecture=arch, config=config, source=(pathlib.Path(service['build']['context']) / 'marker').read_text())
  if settings.get('build_fail') or settings.get('build_fail_arch') == arch: sys.exit(1)
  layer = b'fixture layer'
  configuration = json.dumps({'architecture': arch, 'os': 'linux',
    'config': {'Labels': service['build']['labels']}, 'rootfs': {'type': 'layers', 'diff_ids': [digest(layer)]}})
  config_digest = digest(configuration.encode())
  engine_id = config_digest if settings.get('classic_store') else 'sha256:' + ('a' if arch == 'amd64' else 'b') * 64
  images[service['image']] = {'architecture': arch, 'engine_id': engine_id,
    'config': configuration, 'config_digest': config_digest, 'labels': service['build']['labels']}
  store.write_text(json.dumps(images))
  (root / 'alias').write_text('sha256:' + 'c' * 64)
elif args[:2] == ['image', 'inspect']:
  record('inspect')
  image = images[args[-1]]
  if settings.get('inspect_fail'): sys.exit(1)
  print(json.dumps({'Id': image['engine_id'], 'Os': 'linux',
    'Architecture': settings.get('wrong_architecture', image['architecture']), 'Config': {'Labels': image['labels']}}))
elif args[:2] == ['image', 'tag']:
  record('alias')
  if settings.get('alias_fail'): sys.exit(1)
  (root / 'alias').write_text(images[args[2]]['engine_id'] if args[2] in images else args[2])
elif args[:2] == ['image', 'load']:
  record('load')
  with tarfile.open(args[args.index('--input') + 1], 'r:*') as archive:
    metadata = json.load(archive.extractfile('manifest.json'))[0]
    configuration = archive.extractfile(metadata['Config']).read()
    config = json.loads(configuration)
  images[metadata['RepoTags'][0]] = {'architecture': config['architecture'],
    'engine_id': 'sha256:' + 'f' * 64, 'config': configuration.decode(),
    'config_digest': digest(configuration), 'labels': config['config']['Labels']}
  store.write_text(json.dumps(images))
elif args[:2] == ['image', 'save']:
  record('save')
  image = images[args[-1]]
  if settings.get('export_fail_arch') == image['architecture']: sys.exit(1)
  config = image['config'].encode()
  layer = b'fixture layer'
  layer_path = 'blobs/sha256/' + digest(layer).split(':')[1]
  cfg_path = 'blobs/sha256/' + image['config_digest'].split(':')[1]
  metadata = [{'Config': cfg_path, 'RepoTags': [args[-1]], 'Layers': [layer_path]}]
  with tarfile.open(args[args.index('--output') + 1], 'w') as archive:
    entries = [(cfg_path, config), ('manifest.json', json.dumps(metadata).encode())]
    if not settings.get('missing_layer'): entries.append((layer_path, layer))
    for name, data in entries:
      info = tarfile.TarInfo(name); info.size = len(data); archive.addfile(info, io.BytesIO(data))
elif args[0] == 'push':
  record('package-push')
  if settings.get('pause_push'):
    import time; time.sleep(30)
  image = images[args[-1]]
  if settings.get('push_fail_arch') == image['architecture']:
    sys.stderr.write('registry denied fixture-private-token'); sys.exit(1)
  image['pushed'] = True
  store.write_text(json.dumps(images))
elif args[:3] == ['buildx', 'imagetools', 'inspect']:
  reference = args[-1]
  index_path = root / 'index.json'
  expected = urlsplit(settings['origin']).netloc + '/dev/baikal-docker:' + settings['tag']
  if reference == expected:
    if settings.get('registry_auth_fail'):
      sys.stderr.write('unauthorized'); sys.exit(1)
    if settings.get('existing_image'):
      print('{}')
    elif index_path.exists():
      index = json.loads(index_path.read_text())
      if settings.get('wrong_index'): index['manifests'] = []
      if '--raw' not in args: index['digest'] = digest(index_path.read_bytes())
      print(json.dumps(index))
    else:
      sys.stderr.write('ERROR: ' + reference + ': not found'); sys.exit(1)
  else:
    image = next((v for k,v in images.items() if k == reference or reference.endswith('@' + descriptor(v)['digest'])), None)
    if not image or not image.get('pushed'): sys.exit(1)
    value = manifest(image) if '--raw' in args else descriptor(image)
    if settings.get('wrong_config') and '--raw' in args: value['config']['digest'] = 'sha256:' + 'd' * 64
    if settings.get('attestations') and reference in images:
      value = {'schemaVersion': 2, 'manifests': [descriptor(image), {
        'digest': 'sha256:' + 'e' * 64, 'platform': {'os': 'unknown', 'architecture': 'unknown'},
        'annotations': {'vnd.docker.reference.type': 'attestation-manifest'}}]}
      if settings.get('ambiguous_index'): value['manifests'].append(descriptor(image))
    print(json.dumps(value))
elif args[:2] == ['manifest', 'create']:
  record('index-create')
  children = [next(v for v in images.values() if child.endswith('@' + descriptor(v)['digest'])) for child in args[3:]]
  (root / 'index.json').write_text(json.dumps({'schemaVersion': 2,
    'mediaType': 'application/vnd.docker.distribution.manifest.list.v2+json', 'manifests': [descriptor(v) for v in children]}))
elif args[:2] == ['manifest', 'annotate']:
  pass
elif args[:2] == ['manifest', 'push']:
  record('index-push')
  if settings.get('index_fail'): sys.exit(1)
  settings['existing_image'] = False
  (root / 'settings.json').write_text(json.dumps(settings))
  print(digest((root / 'index.json').read_bytes()))
elif args[:2] == ['image', 'rm']:
  assert '-baikal-release-' in args[-1]
  record('cleanup')
  if settings.get('cleanup_fail'): sys.exit(1)
  images.pop(args[-1], None)
  store.write_text(json.dumps(images))
else:
  sys.stderr.write('unsupported fixture command ' + repr(args)); sys.exit(2)
'''


class ReleaseTests(unittest.TestCase):
  @classmethod
  def setUpClass(cls):
    for tool in ('git', 'curl', 'openssl', 'bash', 'python3', 'tar'):
      if not shutil.which(tool):
        raise unittest.SkipTest(f'Missing test dependency: {tool}')
    cls.cert_temp = tempfile.TemporaryDirectory()
    cls.certs = Path(cls.cert_temp.name)
    command('openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1',
            '-subj', '/CN=Release test CA', '-keyout', str(cls.certs / 'ca.key'),
            '-out', str(cls.certs / 'ca.crt'))
    for name, host in [('server', 'localhost'), ('wrong', 'wrong.invalid')]:
      command('openssl', 'req', '-newkey', 'rsa:2048', '-nodes', '-subj', '/CN=' + host,
              '-keyout', str(cls.certs / (name + '.key')), '-out', str(cls.certs / (name + '.csr')))
      extension = cls.certs / (name + '.ext')
      alternatives = host + (',DNS:' + socket.gethostname() if name == 'server' else '')
      extension.write_text('subjectAltName=DNS:' + alternatives + '\nextendedKeyUsage=serverAuth\n')
      command('openssl', 'x509', '-req', '-in', str(cls.certs / (name + '.csr')),
              '-CA', str(cls.certs / 'ca.crt'), '-CAkey', str(cls.certs / 'ca.key'),
              '-CAcreateserial', '-days', '1', '-extfile', str(extension),
              '-out', str(cls.certs / (name + '.pem')))

  @classmethod
  def tearDownClass(cls):
    cls.cert_temp.cleanup()

  def setUp(self):
    self.temp = tempfile.TemporaryDirectory()
    self.addCleanup(self.temp.cleanup)
    self.base = Path(self.temp.name)
    self.repo = self.base / 'repo'
    self.remote = self.base / 'remote.git'
    self.home = self.base / 'home'
    self.bin = self.base / 'bin'
    for path in (self.repo, self.home, self.bin):
      path.mkdir()
    command('git', 'init', str(self.repo))
    command('git', 'init', '--bare', str(self.remote))
    command('git', 'config', 'user.name', 'fixture-user', cwd=self.repo)
    command('git', 'config', 'user.email', 'release@example.invalid', cwd=self.repo)
    (self.repo / 'scripts').mkdir()
    for name in ('release.sh', 'release.py', 'release_support.py'):
      shutil.copy2(ROOT / 'scripts' / name, self.repo / 'scripts' / name)
    shutil.copy2(ROOT / 'docker-compose.yml', self.repo / 'docker-compose.yml')
    (self.repo / 'marker').write_text('captured source')
    (self.repo / '.gitignore').write_text('data/\n__pycache__/\ndist/\n')
    command('git', 'add', '.', cwd=self.repo)
    command('git', 'commit', '-m', 'Fixture', cwd=self.repo)
    self.commit = command('git', 'rev-parse', 'HEAD', cwd=self.repo)
    command('git', 'remote', 'add', 'origin', str(self.remote), cwd=self.repo)
    self.settings = {'repo': str(self.repo)}
    self.events = self.home / 'events'
    self.events.write_text('')
    docker = self.bin / 'docker'
    docker.write_text(FAKE_DOCKER)
    docker.chmod(0o755)
    curl = self.bin / 'curl'
    curl.write_text('#!/usr/bin/env python3\nimport json, os, sys\n'
                    'with open(os.environ["HOME"] + "/curl-args", "a") as out:\n'
                    '  out.write(json.dumps(sys.argv[1:]) + "\\n")\n'
                    f'os.execv({shutil.which("curl")!r}, ["curl"] + sys.argv[1:])\n')
    curl.chmod(0o755)
    hook = self.remote / 'hooks' / 'post-receive'
    hook.write_text('#!/usr/bin/env python3\nimport json\n'
                    f'with open({str(self.events)!r}, "a") as out:\n'
                    '  out.write(json.dumps({"event": "push"}) + "\\n")\n')
    hook.chmod(0o755)
    self.payload = None
    self.attachments = []
    self.asset_bytes = {}
    self.linked = True
    self.requests = []
    self.start_server()
    self.origin = self.url + '/dev/baikal-docker.git'
    command('git', 'remote', 'set-url', 'origin', self.origin, cwd=self.repo)
    self.settings.update(origin=self.origin, remote=str(self.remote))
    # Route only Git network operations to the disposable bare repository.
    # Origin discovery and URL rewriting still use the real Git configuration.
    git = self.bin / 'git'
    git.write_text('#!/usr/bin/env python3\nimport json, os, sys\n'
                   'args = sys.argv[1:]\n'
                   'settings = json.load(open(os.environ["HOME"] + "/settings.json"))\n'
                   'with open(os.environ["HOME"] + "/git-args", "a") as out:\n'
                   '  out.write(json.dumps(args) + "\\n")\n'
                   'if args and args[0] in ("ls-remote", "push", "fetch"):\n'
                   '  args = [settings["remote"] if arg == settings["origin"] else arg for arg in args]\n'
                   f'os.execv({shutil.which("git")!r}, ["git"] + args)\n')
    git.chmod(0o755)
    self.env = dict(os.environ, HOME=str(self.home), PATH=str(self.bin) + ':' + os.environ['PATH'],
                    TMPDIR=str(self.base), NO_PROXY='localhost,127.0.0.1', no_proxy='localhost,127.0.0.1',
                    FORGEJO_TOKEN=TOKEN,
                    FORGEJO_CA_CERT=str(self.certs / 'ca.crt'))
    self.env.pop('GIT_DIR', None)
    self.env.pop('GIT_WORK_TREE', None)

  def start_server(self, certificate='server'):
    test = self

    class Handler(http.server.BaseHTTPRequestHandler):
      def log_message(self, *_):
        pass

      def handle(self):
        try:
          super().handle()
        except (BrokenPipeError, ConnectionResetError):
          # Clients rejecting TLS certificates can close before sending HTTP.
          pass

      def reply(self, status, data):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

      def do_GET(self):
        test.requests.append(('GET', self.path))
        if self.headers.get('Authorization') != 'token ' + TOKEN or test.settings.get('auth_fail'):
          return self.reply(401, {'message': TOKEN})
        if self.path == '/forgejo/api/v1/repos/dev/baikal-docker':
          if test.settings.get('repository_status'):
            return self.reply(test.settings['repository_status'], {})
          return self.reply(200, {'full_name': test.settings.get('full_name', 'dev/baikal-docker'),
                                 'id': 17, 'clone_url': test.settings.get('clone_url', test.origin),
                                 'ssh_url': test.settings.get('ssh_url', 'git@localhost:dev/baikal-docker.git')})
        if self.path == '/forgejo/api/v1/user':
          return self.reply(403, {'message': TOKEN})
        if self.path.startswith('/forgejo/api/v1/packages/'):
          if not (test.home / 'index.json').exists():
            return self.reply(200, [])
          if test.settings.get('mutate_git_rewrite'):
            command('git', 'config', 'url.' + str(test.remote) + '.insteadOf', test.origin, cwd=test.repo)
          return self.reply(200, [{'type': 'container', 'name': 'baikal-docker',
            'repository': {'id': 99 if test.settings.get('wrong_package') else 17} if test.linked else None}])
        if self.path == '/forgejo/api/v1/repos/dev/baikal-docker/releases/1/assets':
          if test.settings.get('wrong_asset_list'):
            return self.reply(200, {})
          return self.reply(200, [] if test.settings.get('missing_asset') else test.attachments)
        if self.path.startswith('/forgejo/downloads/'):
          name = self.path.rsplit('/', 1)[1]
          data = test.asset_bytes[name]
          if test.settings.get('corrupt_download'): data = b'corrupt'
          self.send_response(200)
          self.send_header('Content-Length', str(len(data)))
          self.end_headers()
          self.wfile.write(data)
          return
        if '/releases/tags/' in self.path:
          if test.settings.get('lookup_status'):
            return self.reply(test.settings['lookup_status'], {})
          if test.settings.get('existing_release'):
            return self.reply(200, {'id': 1, 'tag_name': test.tag, 'html_url': test.url + '/dev/baikal-docker/releases/1'})
          return self.reply(404, {})
        if '/tags/' in self.path:
          commit = command('git', 'rev-parse', test.tag + '^{}', cwd=test.remote)
          return self.reply(200, {'commit': {'sha': test.settings.get('resolved_commit', commit)}})
        self.reply(500, {})

      def do_POST(self):
        test.requests.append(('POST', self.path))
        if '/-/link/' in self.path:
          test.linked = True
          if test.settings.get('wrong_empty_response'):
            return self.reply(201, {'unexpected': True})
          self.send_response(500 if test.settings.get('link_fail') else 201)
          self.send_header('Content-Length', '0')
          self.end_headers()
          return
        data = self.rfile.read(int(self.headers['Content-Length']))
        if '/assets?' in self.path:
          from email.parser import BytesParser
          from email.policy import default
          from urllib.parse import parse_qs, urlsplit
          message = BytesParser(policy=default).parsebytes(
            ('Content-Type: ' + self.headers['Content-Type'] + '\r\nMIME-Version: 1.0\r\n\r\n').encode() + data)
          part = list(message.iter_parts())[0]
          assert part.get_param('name', header='content-disposition') == 'attachment'
          name = parse_qs(urlsplit(self.path).query)['name'][0]
          contents = part.get_payload(decode=True)
          with test.events.open('a') as out:
            out.write(json.dumps({'event': 'upload', 'name': name}) + '\n')
          if test.settings.get('upload_fail') == len(test.attachments) + 1:
            return self.reply(test.settings.get('upload_status', 500), {})
          test.asset_bytes[name] = contents
          attachment = {'id': len(test.attachments) + 1, 'name': name, 'size': len(contents),
            'browser_download_url': test.url + '/downloads/' + name}
          if test.settings.get('wrong_asset_size'): attachment['size'] += 1
          test.attachments.append(attachment)
          return self.reply(201, attachment)
        test.payload = json.loads(data)
        with test.events.open('a') as out:
          out.write(json.dumps({'event': 'post'}) + '\n')
        if test.settings.get('post_fail'):
          return self.reply(500, {'message': TOKEN})
        self.reply(201, {'id': 1, 'tag_name': test.settings.get('returned_tag', test.tag),
                         'html_url': test.settings.get('release_url', test.url + '/dev/baikal-docker/releases/1')})

      def do_PATCH(self):
        test.requests.append(('PATCH', self.path))
        test.payload = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        self.reply(200, {'id': 1, 'tag_name': test.tag, 'html_url': test.url + '/dev/baikal-docker/releases/1'})

      def do_DELETE(self):
        test.requests.append(('DELETE', self.path))
        identifier = int(self.path.rsplit('/', 1)[1])
        test.attachments = [item for item in test.attachments if item['id'] != identifier]
        self.send_response(204)
        self.send_header('Content-Length', '0')
        self.end_headers()

    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(self.certs / (certificate + '.pem'), self.certs / (certificate + '.key'))
    server.socket = context.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    self.addCleanup(server.server_close)
    self.addCleanup(server.shutdown)
    self.url = f'https://localhost:{server.server_port}/forgejo'

  def release(self, tag='v0.1.0', *, build_only=False, rerelease=False, answer=None, **env):
    self.tag = tag
    self.settings['tag'] = tag
    (self.home / 'settings.json').write_text(json.dumps(self.settings))
    environment = dict(self.env, **env)
    args = [str(self.repo / 'scripts' / 'release.sh')]
    if build_only:
      args.append('--build-only')
    if rerelease:
      args.append('--rerelease')
    result = subprocess.run([*args, tag], cwd=self.base,
                            env=environment, input=answer, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    self.assertNotIn(TOKEN, result.stdout + result.stderr)
    if (self.home / 'curl-args').exists():
      text = (self.home / 'curl-args').read_text()
      self.assertNotIn(TOKEN, text)
      for line in text.splitlines():
        self.assertEqual(json.loads(line)[0], '-q')
    self.records = [json.loads(line) for line in self.events.read_text().splitlines()]
    for record in self.records:
      if 'environment' in record:
        self.assertFalse(any(k.startswith(('FORGEJO_', 'COMPOSE_')) for k in record['environment']))
    for record in self.records:
      if record['event'] == 'build':
        self.assertNotIn('SSL_CERT_FILE', record['environment'])
        self.assertNotIn('docker-auth', record['environment'].get('DOCKER_CONFIG', ''))
    return result

  def assert_no_publication(self):
    self.assertEqual(command('git', 'tag', cwd=self.repo), '')
    self.assertEqual(command('git', 'tag', cwd=self.remote), '')
    self.assertIsNone(self.payload)
    self.assertFalse(any(record['event'] == 'package-push' for record in self.records))

  def test_success_source_order_payload_and_cleanup(self):
    self.settings['mutate_source'] = True
    (self.repo / 'data').mkdir()
    (self.repo / 'data' / 'ignored').write_text('persistent')
    result = self.release('v0.1.0-rc.1', COMPOSE_FILE='/unrelated', BAIKAL_VERSION='hostile',
                          COMPOSE_PROJECT_NAME='hostile')
    self.assertEqual(result.returncode, 0, result.stderr)
    stages = [r['event'] for r in self.records]
    self.assertEqual(stages.count('build'), 2)
    self.assertEqual(stages.count('save'), 2)
    self.assertLess(max(i for i, event in enumerate(stages) if event == 'save'), stages.index('package-push'))
    for before, after in zip(['package-push', 'index-push', 'push', 'post', 'upload'], ['index-push', 'push', 'post', 'upload', 'cleanup']):
      self.assertLess(stages.index(before), stages.index(after))
    self.assertEqual(next(r['source'] for r in self.records if r['event'] == 'build'), 'captured source')
    self.assertEqual(command('git', 'rev-parse', self.tag + '^{}', cwd=self.remote), self.commit)
    self.assertEqual(command('git', 'cat-file', '-t', self.tag, cwd=self.repo), 'tag')
    self.assertEqual(self.payload['target_commitish'], self.commit)
    self.assertEqual(self.payload['tag_name'], self.tag)
    self.assertTrue(self.payload['prerelease'])
    self.assertFalse(self.payload['draft'])
    self.assertIn(IMAGE_ID, self.payload['body'])
    self.assertIn('linux/amd64, linux/arm64', self.payload['body'])
    self.assertEqual(len(self.attachments), 4)
    self.assertIn('linux-amd64.tar.gz', self.attachments[0]['name'])
    for attachment in self.attachments:
      name = attachment['name']
      if name.endswith('.tar.gz'):
        expected = hashlib.sha256(self.asset_bytes[name]).hexdigest() + '  ' + name + '\n'
        self.assertEqual(self.asset_bytes[name + '.sha256'].decode(), expected)
    self.assertIn(self.url + '/dev/baikal-docker/releases/1', result.stdout)
    self.assertEqual((self.home / 'alias').read_text(), IMAGE_ID)
    headers = [json.loads(line)[json.loads(line).index('--header') + 1]
               for line in (self.home / 'curl-args').read_text().splitlines()]
    self.assertTrue(all(not Path(header[1:]).exists() for header in headers))

  def test_build_failure(self):
    self.settings['build_fail'] = True
    result = self.release()
    self.assertNotEqual(result.returncode, 0)
    self.assertIn('during build', result.stderr)
    self.assert_no_publication()

  def test_alias_failure(self):
    self.settings['alias_fail'] = True
    self.assertNotEqual(self.release().returncode, 0)
    self.assert_no_publication()

  def test_push_failure(self):
    hook = self.remote / 'hooks' / 'pre-receive'
    hook.write_text('#!/bin/sh\nexit 1\n')
    hook.chmod(0o755)
    result = self.release()
    self.assertNotEqual(result.returncode, 0)
    self.assertIn('Local tag remains', result.stderr)
    self.assertEqual(command('git', 'tag', cwd=self.repo), self.tag)
    self.assertEqual(command('git', 'tag', cwd=self.remote), '')
    self.assertIsNone(self.payload)

  def test_post_failure(self):
    self.settings['post_fail'] = True
    result = self.release()
    self.assertNotEqual(result.returncode, 0)
    self.assertIn('Remote tag remains', result.stderr)
    self.assertEqual(command('git', 'rev-parse', self.tag + '^{}', cwd=self.remote), self.commit)

  def test_published_tag_mismatch(self):
    self.settings['returned_tag'] = 'v9.0.0'
    result = self.release()
    self.assertNotEqual(result.returncode, 0)
    self.assertIn('already be published', result.stderr)

  def test_published_commit_mismatch(self):
    self.settings['resolved_commit'] = 'b' * 40
    result = self.release()
    self.assertNotEqual(result.returncode, 0)
    self.assertIn('already be published', result.stderr)

  def test_cleanup_failure_preserves_success(self):
    self.settings['cleanup_fail'] = True
    result = self.release()
    self.assertEqual(result.returncode, 0, result.stderr)
    self.assertIn('cleanup failed', result.stderr)

  def test_existing_local_tag(self):
    command('git', 'tag', 'v0.1.0', cwd=self.repo)
    (self.repo / 'marker').write_text('later source')
    command('git', 'add', 'marker', cwd=self.repo)
    command('git', 'commit', '-m', 'Later source', cwd=self.repo)
    result = self.release()
    self.assertEqual(result.returncode, 0, result.stderr)
    self.assertIn('rebuilding its commit locally', result.stderr)
    self.assertIn(self.commit, result.stdout)
    self.assertEqual(next(record['source'] for record in self.records if record['event'] == 'build'), 'captured source')
    self.assertEqual(self.requests, [])
    self.assertEqual(command('git', 'tag', cwd=self.remote), '')
    archives = list((self.repo / 'dist').glob('*/*/*.tar.gz'))
    self.assertEqual(len(archives), 2)
    self.assertEqual(len(list((self.repo / 'dist').glob('*/*/*.tar.gz.sha256'))), 2)
    self.assertEqual(command('git', 'status', '--porcelain', cwd=self.repo), '')
    self.assertFalse(any(record['event'] in ('login', 'package-push', 'cleanup') for record in self.records))
    self.assertIsNone(self.payload)

  def test_existing_remote_tag(self):
    command('git', 'push', str(self.remote), 'HEAD:refs/tags/v0.1.0', cwd=self.repo)
    result = self.release()
    self.assertEqual(result.returncode, 0, result.stderr)
    self.assertIn('Existing remote tag', result.stderr)
    self.assertIn(self.commit, result.stdout)
    self.assertEqual(self.requests, [])
    self.assertEqual(command('git', 'tag', cwd=self.repo), '')
    self.assertIsNone(self.payload)

  def test_build_only_needs_no_forgejo_token_and_creates_no_tag(self):
    result = self.release('v0.2.0-local', build_only=True, FORGEJO_TOKEN='')
    self.assertEqual(result.returncode, 0, result.stderr)
    self.assertIn('Local rebuild completed', result.stderr)
    self.assertEqual(self.requests, [])
    self.assertEqual(command('git', 'tag', cwd=self.repo), '')
    self.assertEqual(command('git', 'tag', cwd=self.remote), '')
    self.assertFalse(any(record['event'] in ('login', 'package-push') for record in self.records))

  def test_remote_tag_rebuild_fetches_missing_source_without_creating_local_tag(self):
    other = self.base / 'remote-source'
    command('git', 'clone', '--no-local', str(self.repo), str(other))
    command('git', 'config', 'user.name', 'fixture-user', cwd=other)
    command('git', 'config', 'user.email', 'fixture@example.invalid', cwd=other)
    (other / 'marker').write_text('remote tagged source')
    command('git', 'add', 'marker', cwd=other)
    command('git', 'commit', '-m', 'Remote tagged source', cwd=other)
    remote_commit = command('git', 'rev-parse', 'HEAD', cwd=other)
    command('git', 'push', str(self.remote), 'HEAD:refs/tags/v0.2.0-remote', cwd=other)
    result = self.release('v0.2.0-remote', FORGEJO_TOKEN='')
    self.assertEqual(result.returncode, 0, result.stderr)
    self.assertIn(remote_commit, result.stdout)
    self.assertEqual(next(record['source'] for record in self.records if record['event'] == 'build'), 'remote tagged source')
    self.assertEqual(command('git', 'tag', cwd=self.repo), '')
    self.assertEqual(self.requests, [])

  def test_rerelease_requires_confirmation_and_no_defaults_to_local(self):
    command('git', 'tag', 'v0.2.0', cwd=self.repo)
    result = self.release('v0.2.0', rerelease=True, answer='no\n', FORGEJO_TOKEN='')
    self.assertEqual(result.returncode, 0, result.stderr)
    self.assertIn('Rebuild and re-release it?', result.stderr)
    self.assertIn('Local rebuild selected', result.stderr)
    self.assertEqual(self.requests, [])

  def test_confirmed_rerelease_updates_assets_and_preserves_existing_tag(self):
    command('git', 'tag', '-a', 'v0.2.0', '-m', 'Original tag', cwd=self.repo)
    command('git', 'push', str(self.remote), 'refs/tags/v0.2.0', cwd=self.repo)
    original_tag = command('git', 'rev-parse', 'refs/tags/v0.2.0', cwd=self.remote)
    self.settings.update(existing_release=True, existing_image=True)
    old_name = 'baikal-docker-v0.2.0-linux-amd64.tar.gz'
    self.attachments = [{'id': 101, 'name': old_name, 'size': 3, 'browser_download_url': self.url + '/downloads/' + old_name},
                        {'id': 102, 'name': 'unrelated.txt', 'size': 3, 'browser_download_url': self.url + '/downloads/unrelated.txt'}]
    result = self.release('v0.2.0', rerelease=True, answer='yes\n')
    self.assertEqual(result.returncode, 0, result.stderr)
    self.assertIn('Re-release confirmed', result.stderr)
    self.assertTrue(any(method == 'PATCH' for method, path in self.requests))
    self.assertTrue(any(method == 'DELETE' and path.endswith('/101') for method, path in self.requests))
    self.assertFalse(any(method == 'DELETE' and path.endswith('/102') for method, path in self.requests))
    self.assertEqual(command('git', 'rev-parse', 'refs/tags/v0.2.0', cwd=self.remote), original_tag)
    self.assertEqual(len(self.attachments), 5)
    self.assertIsNone(self.payload.get('tag_name'))
    self.assertIsNone(self.payload.get('target_commitish'))

  def test_rerelease_rejects_conflicting_local_and_remote_commits(self):
    command('git', 'tag', 'v0.2.0', cwd=self.repo)
    (self.repo / 'marker').write_text('different remote source')
    command('git', 'add', 'marker', cwd=self.repo)
    command('git', 'commit', '-m', 'Different remote source', cwd=self.repo)
    command('git', 'push', str(self.remote), 'HEAD:refs/tags/v0.2.0', cwd=self.repo)
    result = self.release('v0.2.0', rerelease=True, answer='yes\n')
    self.assertNotEqual(result.returncode, 0)
    self.assertIn('different commits', result.stderr)
    self.assertEqual(self.requests, [])
    self.assertFalse(any(record['event'] == 'build' for record in self.records))

  def test_rerelease_without_existing_tag_is_rejected(self):
    result = self.release('v0.2.0', rerelease=True, answer='yes\n')
    self.assertNotEqual(result.returncode, 0)
    self.assertIn('requires an existing Git', result.stderr)
    self.assert_no_publication()

  def test_rerelease_asset_failure_reports_deleted_asset_and_recovery(self):
    command('git', 'tag', 'v0.2.0', cwd=self.repo)
    self.settings.update(existing_release=True, upload_fail=1)
    old_name = 'baikal-docker-v0.2.0-linux-amd64.tar.gz'
    self.attachments = [{'id': 101, 'name': old_name, 'size': 3, 'browser_download_url': self.url + '/downloads/' + old_name}]
    result = self.release('v0.2.0', rerelease=True, answer='yes\n')
    self.assertNotEqual(result.returncode, 0)
    import re
    recovery = Path(re.search(r'Recovery files: (.+)', result.stderr)[1])
    state = json.loads((recovery / 'state.json').read_text())
    self.assertEqual(state['progress']['deleted_assets'], [old_name])
    self.assertEqual(len(list(recovery.glob('*.tar.gz*'))), 4)

  def test_remote_lookup_failure(self):
    self.settings['remote'] = str(self.base / 'missing')
    self.assertNotEqual(self.release().returncode, 0)
    self.assert_no_publication()

  def test_dirty_source(self):
    (self.repo / 'untracked').write_text('dirty')
    result = self.release()
    self.assertIn('clean', result.stderr)
    self.assert_no_publication()

  def test_invalid_inputs(self):
    cases = [('bad', {}), ('v01.0.0', {}), ('v1.0.0', {'FORGEJO_TOKEN': ''}),
             ('v1.0.0', {'FORGEJO_TOKEN': TOKEN + '\n'}),
             ('v1.0.0', {'FORGEJO_CA_CERT': str(self.base / 'missing.crt')})]
    for tag, env in cases:
      with self.subTest(tag=tag, env=list(env)):
        self.assertNotEqual(self.release(tag, **env).returncode, 0)
        self.assert_no_publication()

  def test_auth_failure(self):
    self.settings['auth_fail'] = True
    result = self.release()
    self.assertIn('HTTP 401', result.stderr)
    self.assert_no_publication()

  def test_git_username_is_used_without_user_profile_permission(self):
    result = self.release()
    self.assertEqual(result.returncode, 0, result.stderr)
    self.assertFalse(any(path.endswith('/api/v1/user') for method, path in self.requests))
    login = next(record for record in self.records if record['event'] == 'login')
    self.assertEqual(login['args'][login['args'].index('--username') + 1], 'fixture-user')

  def test_progress_logs_show_stages_and_http_status_without_secrets(self):
    result = self.release()
    self.assertEqual(result.returncode, 0, result.stderr)
    for message in ('Checking release prerequisites', 'Preflight passed', 'Building linux/amd64',
                    'Building linux/arm64', 'Archive ready:', 'Pushing linux/amd64 package',
                    'Published and verified index', 'Creating Forgejo release', 'Uploading ',
                    'Downloading and checking', 'Release completed successfully', 'Cleaning up'):
      self.assertIn(message, result.stderr)
    self.assertIn('[release +', result.stderr)
    self.assertIn('HTTP 200', result.stderr)
    self.assertIn('HTTP 201', result.stderr)
    self.assertNotIn('Authorization:', result.stderr)
    self.assertNotIn('Content-Type:', result.stderr)

  def test_missing_git_username_stops_before_registry_login(self):
    command('git', 'config', '--unset', 'user.name', cwd=self.repo)
    result = self.release()
    self.assertIn('Git user.name', result.stderr)
    self.assert_no_publication()
    self.assertFalse(any(record['event'] == 'login' for record in self.records))

  def test_display_name_is_rejected_as_registry_username(self):
    command('git', 'config', 'user.name', 'Release Test', cwd=self.repo)
    result = self.release()
    self.assertIn('Git user.name', result.stderr)
    self.assert_no_publication()

  def test_existing_release(self):
    self.settings['existing_release'] = True
    result = self.release()
    self.assertIn('release already exists', result.stderr)
    self.assert_no_publication()

  def test_destination_mismatch(self):
    self.settings['clone_url'] = str(self.base / 'elsewhere.git')
    result = self.release()
    self.assertIn('do not match', result.stderr)
    self.assert_no_publication()
    self.assertNotIn('build', [r['event'] for r in self.records])

  def test_api_repository_name_mismatch(self):
    self.settings['full_name'] = 'other/repository'
    self.assertIn('do not match', self.release().stderr)
    self.assert_no_publication()

  def test_separate_fetch_and_push_destinations(self):
    command('git', 'remote', 'set-url', 'origin', str(self.base / 'missing-fetch'), cwd=self.repo)
    command('git', 'remote', 'set-url', '--push', 'origin', self.origin, cwd=self.repo)
    result = self.release()
    self.assertEqual(result.returncode, 0, result.stderr)

  def test_push_url_rewriting(self):
    command('git', 'remote', 'set-url', 'origin', 'fixture:repo', cwd=self.repo)
    command('git', 'config', 'url.' + self.origin + '.pushInsteadOf', 'fixture:repo', cwd=self.repo)
    result = self.release()
    self.assertEqual(result.returncode, 0, result.stderr)

  def test_local_push_destination_is_rejected(self):
    command('git', 'remote', 'set-url', 'origin', '../remote.git', cwd=self.repo)
    result = self.release()
    self.assertNotEqual(result.returncode, 0)
    self.assertIn('must use SSH or HTTPS', result.stderr)
    self.assert_no_publication()

  def test_only_selected_tag_is_pushed(self):
    command('git', 'tag', '-a', 'unrelated', '-m', 'Unrelated tag', cwd=self.repo)
    command('git', 'config', 'push.followTags', 'true', cwd=self.repo)
    result = self.release()
    self.assertEqual(result.returncode, 0, result.stderr)
    self.assertEqual(command('git', 'tag', cwd=self.remote), self.tag)

  def test_unexpected_lookup_status(self):
    for status in (401, 403, 500):
      with self.subTest(status=status):
        self.settings['lookup_status'] = status
        result = self.release()
        self.assertIn('HTTP ' + str(status), result.stderr)
        self.assert_no_publication()

  def test_redirect_is_rejected(self):
    (self.home / '.curlrc').write_text('insecure\nlocation\n')
    self.settings['repository_status'] = 302
    result = self.release()
    self.assertIn('HTTP 302', result.stderr)
    self.assertEqual(len(self.requests), 1)
    self.assert_no_publication()

  def test_invalid_release_url(self):
    self.settings['release_url'] = 'http://localhost/release'
    result = self.release()
    self.assertIn('already be published', result.stderr)
    self.assertNotEqual(result.returncode, 0)

  def test_multiple_push_destinations(self):
    command('git', 'remote', 'set-url', '--add', '--push', 'origin', str(self.remote), cwd=self.repo)
    command('git', 'remote', 'set-url', '--add', '--push', 'origin', str(self.base / 'other.git'), cwd=self.repo)
    result = self.release()
    self.assertIn('exactly one', result.stderr)
    self.assert_no_publication()

  def test_untrusted_tls_with_hostile_curlrc(self):
    (self.home / '.curlrc').write_text('insecure\nlocation\n')
    result = self.release(FORGEJO_CA_CERT='')
    self.assertIn('transport/TLS', result.stderr)
    self.assert_no_publication()

  def test_wrong_hostname(self):
    self.start_server('wrong')
    self.origin = self.url + '/dev/baikal-docker.git'
    self.settings['origin'] = self.origin
    command('git', 'remote', 'set-url', 'origin', self.origin, cwd=self.repo)
    result = self.release()
    self.assertIn('transport/TLS', result.stderr)
    self.assert_no_publication()

  def test_classic_store_and_attestation_indexes(self):
    self.settings.update(classic_store=True, attestations=True)
    self.assertEqual(self.release().returncode, 0)
    self.assertEqual(len(self.attachments), 4)

  def test_archive_load_uses_saved_reference_with_different_consumer_id(self):
    result = self.release()
    self.assertEqual(result.returncode, 0, result.stderr)
    images = json.loads(self.payload['body'].split('\n\n', 1)[1])
    image = images[0]
    saved = self.base / image['archive']
    saved.write_bytes(self.asset_bytes[image['archive']])
    command('docker', 'image', 'load', '--input', str(saved), cwd=self.base, env=self.env)
    loaded = json.loads(command('docker', 'image', 'inspect', '--format', '{{json .}}',
                                image['saved_reference'], cwd=self.base, env=self.env))
    self.assertNotEqual(loaded['Id'], image['engine_id'])
    self.assertEqual(loaded['Architecture'], image['architecture'])
    self.assertEqual(loaded['Config']['Labels']['org.opencontainers.image.revision'], self.commit)
    command('docker', 'image', 'tag', image['saved_reference'], 'baikal-local:0.12.1', cwd=self.base, env=self.env)
    self.assertEqual((self.home / 'alias').read_text(), loaded['Id'])

  def test_package_link_empty_success(self):
    self.linked = False
    result = self.release()
    self.assertEqual(result.returncode, 0, result.stderr)
    self.assertTrue(any('/-/link/' in path for method, path in self.requests if method == 'POST'))

  def test_chained_push_and_fetch_rewrites_rejected_before_build(self):
    command('git', 'remote', 'set-url', 'origin', 'fixture:repo', cwd=self.repo)
    command('git', 'config', 'url.' + self.origin + '.pushInsteadOf', 'fixture:repo', cwd=self.repo)
    command('git', 'config', 'url.' + str(self.remote) + '.insteadOf', self.origin, cwd=self.repo)
    result = self.release()
    self.assertIn('second Git rewrite', result.stderr)
    self.assert_no_publication()
    self.assertEqual(self.requests, [])

  def test_unrelated_git_rewrite_credentials_do_not_reach_arguments(self):
    secret = 'fixture-other-git-token'
    command('git', 'config', 'url.https://someone:' + secret + '@unrelated.invalid/.insteadOf',
            'unrelated:', cwd=self.repo)
    result = self.release()
    self.assertEqual(result.returncode, 0, result.stderr)
    self.assertNotIn(secret, (self.home / 'git-args').read_text())

  def test_registry_config_does_not_modify_user_credentials(self):
    config = self.home / '.docker'
    config.mkdir()
    original = '{"auths":{"unrelated.invalid":{"auth":"unrelated-credential"}},"credsStore":"hostile"}'
    (config / 'config.json').write_text(original)
    result = self.release(DOCKER_CONFIG=str(config))
    self.assertEqual(result.returncode, 0, result.stderr)
    self.assertEqual((config / 'config.json').read_text(), original)
    for record in self.records:
      if record['event'] == 'login':
        self.assertFalse(Path(record['environment']['DOCKER_CONFIG']).exists())

  def test_working_git_environment_cannot_select_another_repository(self):
    result = self.release(GIT_DIR=str(self.base / 'wrong.git'), GIT_WORK_TREE=str(self.base / 'wrong-worktree'))
    self.assertEqual(result.returncode, 0, result.stderr)

  def test_package_link_failure_preserves_artifacts(self):
    self.linked = False
    publication_failure_test('link_fail', True, 'HTTP 500', True)(self)

  def test_empty_link_response_contract(self):
    self.linked = False
    publication_failure_test('wrong_empty_response', True, 'empty-success', True)(self)

  def test_upload_quota_failure(self):
    self.settings['upload_status'] = 413
    publication_failure_test('upload_fail', 1, 'HTTP 413', True, True)(self)

  def test_reflected_token_is_not_used_as_download_or_release_url(self):
    publication_failure_test('release_url', self.url + '/release?token=' + TOKEN,
                             'credential-bearing HTTPS URL', True, True)(self)

  def test_git_rewrite_changed_after_build_is_rejected(self):
    publication_failure_test('mutate_git_rewrite', True, 'second Git rewrite', True)(self)

  def test_ambiguous_attestation_index_rejected(self):
    self.settings['attestations'] = True
    publication_failure_test('ambiguous_index', True, 'ambiguous runnable', True)(self)

  def test_interruption_preserves_only_credential_free_recovery(self):
    self.tag = 'v0.2.0-interrupted'
    self.settings.update(tag=self.tag, pause_push=True)
    (self.home / 'settings.json').write_text(json.dumps(self.settings))
    process = subprocess.Popen([str(self.repo / 'scripts' / 'release.sh'), self.tag], cwd=self.base,
                               env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    self.addCleanup(lambda: process.kill() if process.poll() is None else None)
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
      if any(json.loads(line)['event'] == 'package-push' for line in self.events.read_text().splitlines()):
        break
      if process.poll() is not None:
        self.fail(process.communicate()[1])
      time.sleep(0.05)
    else:
      self.fail('Release did not reach the controlled publication interruption point')
    process.terminate()
    output, errors = process.communicate(timeout=15)
    self.assertEqual(process.returncode, 130, errors)
    self.assertNotIn(TOKEN, output + errors)
    self.assertIn('Recovery files:', errors)
    self.assertEqual(command('git', 'tag', cwd=self.remote), '')
    login = next(json.loads(line) for line in self.events.read_text().splitlines()
                 if json.loads(line)['event'] == 'login')
    self.assertFalse(Path(login['environment']['DOCKER_CONFIG']).exists())


def publication_failure_test(setting, value, expected_stage, attempted=False, git_published=False):
  def check(self):
    self.settings[setting] = value
    result = self.release()
    self.assertNotEqual(result.returncode, 0, result.stdout)
    self.assertIn(expected_stage, result.stderr)
    tags = command('git', 'tag', cwd=self.remote)
    self.assertEqual(tags, self.tag if git_published else '')
    if attempted:
      import re
      recovery = Path(re.search(r'Recovery files: (.+)', result.stderr)[1])
      self.assertEqual(recovery.stat().st_mode & 0o777, 0o700)
      self.assertEqual((recovery / 'state.json').stat().st_mode & 0o777, 0o600)
      self.assertEqual(len(list(recovery.glob('*.tar.gz*'))), 4)
      self.assertNotIn(TOKEN, (recovery / 'state.json').read_text())
      for path in recovery.iterdir():
        self.assertNotIn('auth', path.name)
      state = json.loads((recovery / 'state.json').read_text())
      self.assertTrue(state['progress']['attempted_pushes'])
    else:
      self.assertNotIn('Recovery files:', result.stderr)
      self.assert_no_publication()
  return check


for name, setting, value, stage, attempted, git_published in [
  ('missing_platform', 'missing_platform', True, 'preflight', False, False),
  ('registry_login', 'login_fail', True, 'preflight', False, False),
  ('existing_image', 'existing_image', True, 'already exists', False, False),
  ('registry_auth', 'registry_auth_fail', True, 'unauthorized', False, False),
  ('arm64_build', 'build_fail_arch', 'arm64', 'build arm64', False, False),
  ('image_inspection', 'inspect_fail', True, 'build amd64', False, False),
  ('wrong_architecture', 'wrong_architecture', 'arm64', 'provenance', False, False),
  ('amd64_export', 'export_fail_arch', 'amd64', 'export amd64', False, False),
  ('arm64_export', 'export_fail_arch', 'arm64', 'export arm64', False, False),
  ('missing_layer', 'missing_layer', True, 'missing a referenced member', False, False),
  ('first_package_push', 'push_fail_arch', 'amd64', 'package push amd64', True, False),
  ('second_package_push', 'push_fail_arch', 'arm64', 'package push arm64', True, False),
  ('remote_config_digest', 'wrong_config', True, 'configuration digest', True, False),
  ('index_push', 'index_fail', True, 'package index publication', True, False),
  ('index_verification', 'wrong_index', True, 'index digest or platforms', True, False),
  ('wrong_package', 'wrong_package', True, 'linked to another repository', True, False),
  ('first_asset', 'upload_fail', 1, 'asset upload', True, True),
  ('second_asset', 'upload_fail', 2, 'asset upload', True, True),
  ('third_asset', 'upload_fail', 3, 'asset upload', True, True),
  ('fourth_asset', 'upload_fail', 4, 'asset upload', True, True),
  ('attachment_size', 'wrong_asset_size', True, 'attachment identity or size', True, True),
  ('missing_asset', 'missing_asset', True, 'assets are missing', True, True),
  ('asset_array_shape', 'wrong_asset_list', True, 'JSON response shape', True, True),
  ('corrupt_download', 'corrupt_download', True, 'checksum does not match', True, True),
]:
  setattr(ReleaseTests, 'test_failure_' + name,
          publication_failure_test(setting, value, stage, attempted, git_published))


class ArchiveContractTests(unittest.TestCase):
  def setUp(self):
    import tarfile
    from scripts.release import Release
    temporary = tempfile.TemporaryDirectory()
    self.addCleanup(temporary.cleanup)
    self.base = Path(temporary.name)
    self.release = Release('v0.2.0', temporary.name)
    self.release.labels = {'org.opencontainers.image.revision': 'c' * 40,
                          'org.opencontainers.image.version': 'v0.2.0'}
    self.reference = 'registry.test/dev/baikal-docker:v0.2.0-amd64-staging'
    self.release.images = [{'architecture': 'amd64', 'reference': self.reference, 'engine_id': IMAGE_ID}]
    layer = b'fixture layer'
    cfg = json.dumps({'os': 'linux', 'architecture': 'amd64', 'config': {'Labels': self.release.labels},
      'rootfs': {'diff_ids': ['sha256:' + hashlib.sha256(layer).hexdigest()]}}).encode()
    self.configuration = cfg
    self.digest = 'sha256:' + hashlib.sha256(cfg).hexdigest()
    cfg_path = 'blobs/sha256/' + self.digest.split(':')[1]
    layer_path = 'blobs/sha256/' + hashlib.sha256(layer).hexdigest()
    self.tar = self.base / 'fixture.tar'
    with tarfile.open(self.tar, 'w') as archive:
      for name, data in [(cfg_path, cfg), (layer_path, layer), ('manifest.json', json.dumps([
          {'Config': cfg_path, 'Layers': [layer_path], 'RepoTags': [self.reference]}]).encode())]:
        item = tarfile.TarInfo(name)
        item.size = len(data)
        archive.addfile(item, io.BytesIO(data))

  def save(self, args, **kwargs):
    shutil.copyfile(self.tar, args[args.index('--output') + 1])

  def test_export_records_configuration_digest_and_exact_compressed_checksum(self):
    from unittest.mock import patch
    with patch('scripts.release.run', side_effect=self.save), patch.object(
        self.release, 'inspect_local', return_value={'Id': IMAGE_ID}):
      self.release.export()
    image = self.release.images[0]
    self.assertEqual(image['config_digest'], self.digest)
    self.assertNotEqual(image['config_digest'], image['engine_id'])
    self.assertEqual(image['saved_reference'], self.reference)
    compressed = self.base / image['archive']
    expected = hashlib.sha256(compressed.read_bytes()).hexdigest()
    self.assertEqual((self.base / (image['archive'] + '.sha256')).read_text(), expected + '  ' + image['archive'] + '\n')

  def test_compression_failure_stops_before_publication(self):
    from unittest.mock import patch
    with patch('scripts.release.run', side_effect=self.save), patch.object(
        self.release, 'inspect_local', return_value={'Id': IMAGE_ID}), patch(
        'scripts.release.gzip.GzipFile', side_effect=OSError('disk full')):
      with self.assertRaises(OSError): self.release.export()
    self.assertFalse(self.release.publication_started)
    self.assertEqual(self.release.assets, [])

  def test_checksum_change_stops_before_publication(self):
    from unittest.mock import patch
    from scripts.release import ReleaseError
    with patch('scripts.release.run', side_effect=self.save), patch.object(
        self.release, 'inspect_local', return_value={'Id': IMAGE_ID}), patch(
        'scripts.release.digest_file', side_effect=['a' * 64, 'b' * 64]):
      with self.assertRaisesRegex(ReleaseError, 'checksum'): self.release.export()
    self.assertFalse(self.release.publication_started)
    self.assertEqual(self.release.assets, [])

  def test_classic_layer_corruption_cannot_hide_behind_matching_config(self):
    import tarfile
    from scripts.release_support import validate_archive, ReleaseError
    cfg_path = self.digest.split(':')[1] + '.json'
    with tarfile.open(self.tar, 'w') as archive:
      for name, data in [(cfg_path, self.configuration), ('legacy/layer.tar', b'corrupt layer'),
          ('manifest.json', json.dumps([{'Config': cfg_path, 'Layers': ['legacy/layer.tar'],
                                       'RepoTags': [self.reference]}]).encode())]:
        item = tarfile.TarInfo(name); item.size = len(data); archive.addfile(item, io.BytesIO(data))
    with self.assertRaisesRegex(ReleaseError, 'rootfs digest'):
      validate_archive(self.tar, self.reference, 'amd64', self.release.labels)

  def test_wait_progress_preserves_stdin_and_command_output(self):
    from scripts.release_support import run
    ticks = []
    output = run([sys.executable, '-c', 'import sys,time; value=sys.stdin.read(); time.sleep(0.15); sys.stdout.write(value)'],
                 cwd=self.base, input_text='fixture input', progress=lambda: ticks.append(True), progress_interval=0.03)
    self.assertTrue(ticks)
    self.assertEqual(output, 'fixture input')


class RegistryTLSTests(unittest.TestCase):
  @classmethod
  def setUpClass(cls):
    if not shutil.which('docker'):
      raise unittest.SkipTest('Docker CLI required for real registry TLS checks')
    ReleaseTests.setUpClass()

  @classmethod
  def tearDownClass(cls):
    ReleaseTests.tearDownClass()

  def registry(self, certificate):
    import hashlib
    configuration = json.dumps({'architecture': 'amd64', 'os': 'linux', 'rootfs': {'type': 'layers', 'diff_ids': []}}).encode()
    config_digest = 'sha256:' + hashlib.sha256(configuration).hexdigest()
    manifest = json.dumps({'schemaVersion': 2, 'mediaType': 'application/vnd.oci.image.manifest.v1+json',
      'config': {'mediaType': 'application/vnd.oci.image.config.v1+json', 'digest': config_digest, 'size': len(configuration)},
      'layers': []}).encode()

    class Handler(http.server.BaseHTTPRequestHandler):
      def log_message(self, *_): pass

      def handle(self):
        try: super().handle()
        except (BrokenPipeError, ConnectionResetError): pass

      def reply(self, head=False):
        if self.path.rstrip('/') == '/v2':
          data, kind = b'{}', 'application/json'
        elif '/manifests/' in self.path:
          data, kind = manifest, 'application/vnd.oci.image.manifest.v1+json'
        elif '/blobs/' in self.path:
          data, kind = configuration, 'application/vnd.oci.image.config.v1+json'
        else:
          self.send_error(404); return
        self.send_response(200)
        self.send_header('Docker-Distribution-Api-Version', 'registry/2.0')
        self.send_header('Docker-Content-Digest', 'sha256:' + hashlib.sha256(data).hexdigest())
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        if not head: self.wfile.write(data)

      def do_GET(self): self.reply()
      def do_HEAD(self): self.reply(head=True)

    hostname = socket.gethostname()
    server = http.server.ThreadingHTTPServer((socket.gethostbyname(hostname), 0), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(ReleaseTests.certs / (certificate + '.pem'), ReleaseTests.certs / (certificate + '.key'))
    server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    self.addCleanup(server.server_close)
    self.addCleanup(server.shutdown)
    return f'{hostname}:{server.server_port}/fixture/image:tls'

  def client(self, certificate='server', trusted=True):
    temporary = tempfile.TemporaryDirectory()
    self.addCleanup(temporary.cleanup)
    reference = self.registry(certificate)
    Path(temporary.name, 'config.json').write_text(json.dumps({'auths': {reference.split('/')[0]: {}}}))
    env = {key: value for key, value in os.environ.items()
           if key not in ('SSL_CERT_FILE', 'SSL_CERT_DIR', 'HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY',
                          'http_proxy', 'https_proxy', 'all_proxy', 'DOCKER_HOST', 'DOCKER_CONTEXT')}
    env.update(DOCKER_CONFIG=temporary.name, NO_PROXY='localhost,127.0.0.1,' + socket.gethostname())
    if trusted: env['SSL_CERT_FILE'] = str(ReleaseTests.certs / 'ca.crt')
    return env, reference

  def inspect(self, certificate='server', trusted=True):
    env, reference = self.client(certificate, trusted)
    return subprocess.run(['docker', 'buildx', 'imagetools', 'inspect', '--format', '{{json .Manifest}}',
                           reference], env=env, capture_output=True, text=True, timeout=30)

  def test_custom_ca(self):
    result = self.inspect()
    self.assertEqual(result.returncode, 0, result.stderr)
    self.assertTrue(json.loads(result.stdout)['digest'].startswith('sha256:'))

  def test_untrusted_ca(self):
    result = self.inspect(trusted=False)
    self.assertNotEqual(result.returncode, 0)
    self.assertIn('certificate', result.stderr)

  def test_wrong_hostname(self):
    result = self.inspect('wrong')
    self.assertNotEqual(result.returncode, 0)
    self.assertIn('certificate', result.stderr)

  def test_real_manifest_assembler_accepts_oci_runnable_child(self):
    env, reference = self.client()
    descriptor = json.loads(command('docker', 'buildx', 'imagetools', 'inspect', '--format', '{{json .Manifest}}',
                                    reference, env=env))
    repository = reference.rsplit(':', 1)[0]
    result = subprocess.run(['docker', 'manifest', 'create', repository + ':index',
                             repository + '@' + descriptor['digest']], env=env, capture_output=True,
                            text=True, timeout=30)
    self.assertEqual(result.returncode, 0, result.stderr)
    self.assertIn('Created manifest list', result.stdout)


class DestinationTests(unittest.TestCase):
  @classmethod
  def setUpClass(cls):
    cls.module = importlib.import_module('scripts.release')

  def test_ssh_equivalence(self):
    normalize = self.module.destination
    self.assertEqual(normalize('git@EXAMPLE.test:dev/project.git'),
                     normalize('ssh://git@example.test:22/dev/project/'))
    for url in ('ssh://other@example.test/dev/project.git',
                'ssh://git@elsewhere.test/dev/project.git',
                'ssh://git@example.test:2222/dev/project.git',
                'ssh://git@example.test/dev/Project.git'):
      self.assertNotEqual(normalize(url), normalize('git@example.test:dev/project.git'))

  def test_connection_from_project_origin(self):
    infer = self.module.forgejo_connection
    self.assertEqual(infer('ssh://git@git.lan/dev/baikal-docker.git'),
                     ('https://git.lan', 'dev/baikal-docker'))
    self.assertEqual(infer('git@git.lan:dev/baikal-docker.git'),
                     ('https://git.lan', 'dev/baikal-docker'))
    self.assertEqual(infer('ssh://git@git.lan:2222/dev/baikal-docker.git'),
                     ('https://git.lan', 'dev/baikal-docker'))
    self.assertEqual(infer('https://git.lan:8443/forgejo/dev/baikal-docker.git'),
                     ('https://git.lan:8443/forgejo', 'dev/baikal-docker'))

  def test_invalid_connection_paths(self):
    for url in ('https://git.lan/repository', 'https://git.lan/../repository',
                'https://git.lan/dev/repository?query', 'https://git.lan/dev/repository#fragment',
                'https://user:password@git.lan/dev/repository', '/tmp/local.git',
                'http://git.lan/dev/repository'):
      with self.subTest(url=url), self.assertRaises(self.module.ReleaseError):
        self.module.forgejo_connection(url)

  def test_daemon_security_metadata_and_insecure_targets(self):
    from unittest.mock import patch
    secure = {'RegistryConfig': {'IndexConfigs': {}, 'InsecureRegistryCIDRs': ['127.0.0.0/8']}}
    addresses = [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('192.0.2.10', 0))]
    with patch('socket.getaddrinfo', return_value=addresses):
      self.module.registry_security(secure, 'registry.test', 'unix:///socket')
      for info, endpoint in [({}, 'unix:///socket'),
          ({'RegistryConfig': {'IndexConfigs': {'registry.test': {'Secure': False}}, 'InsecureRegistryCIDRs': []}}, 'unix:///socket'),
          ({'RegistryConfig': {'IndexConfigs': {}, 'InsecureRegistryCIDRs': ['192.0.2.0/24']}}, 'unix:///socket'),
          (secure, 'tcp://remote-daemon:2376')]:
        with self.subTest(info=info, endpoint=endpoint), self.assertRaises(self.module.ReleaseError):
          self.module.registry_security(info, 'registry.test', endpoint)


if __name__ == '__main__':
  unittest.main()
