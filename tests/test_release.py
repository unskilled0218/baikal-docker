"""Disposable end-to-end release checks using real Git, curl, and TLS."""

import http.server
import importlib.util
import json
import os
from pathlib import Path
import shutil
import ssl
import subprocess
import tempfile
import threading
import unittest


ROOT = Path(__file__).resolve().parents[1]
IMAGE_ID = "sha256:" + "a" * 64
TOKEN = "fixture-private-token"


def command(*args, cwd=None, env=None):
  return subprocess.check_output(args, cwd=cwd, env=env, stderr=subprocess.PIPE, text=True).strip()


FAKE_DOCKER = r'''#!/usr/bin/env python3
import json, os, pathlib, sys
args = sys.argv[1:]
root = pathlib.Path(os.environ['HOME'])
settings = json.loads((root / 'settings.json').read_text())
def record(event, **extra):
  with (root / 'events').open('a') as out:
    out.write(json.dumps(dict(event=event, args=args, environment=dict(os.environ), **extra)) + '\n')
if args == ['compose', 'version'] or args == ['info']:
  record('docker-preflight')
elif args[0] == 'compose' and 'config' in args:
  path = pathlib.Path(args[args.index('-f') + 1])
  assert path.name == 'docker-compose.yml'
  assert args[args.index('--env-file') + 1] == '/dev/null'
  record('config', source=(path.parent / 'marker').read_text())
  if settings.get('mutate_source'):
    (pathlib.Path(settings['repo']) / 'marker').write_text('changed later')
  print(json.dumps({'services': {'baikal': {
    'image': 'baikal-local:0.12.1',
    'build': {'context': str(path.parent), 'args': {'BAIKAL_VERSION': '0.12.1', 'BAIKAL_SHA256': 'fixture'}}
  }}}))
elif args[0] == 'compose' and 'build' in args:
  config = json.loads(pathlib.Path(args[args.index('-f') + 1]).read_text())
  service = config['services']['baikal']
  assert service['image'].startswith('baikal-release:')
  record('build', config=config, source=(pathlib.Path(service['build']['context']) / 'marker').read_text())
  if settings.get('build_fail'):
    sys.exit(1)
  # A competing build replaces the configured alias, not the per-run reference.
  (root / 'alias').write_text('sha256:' + 'b' * 64)
elif args[:2] == ['image', 'inspect']:
  assert args[-1].startswith('baikal-release:')
  record('inspect')
  print('sha256:' + 'a' * 64)
elif args[:2] == ['image', 'tag']:
  record('alias')
  if settings.get('alias_fail'):
    sys.exit(1)
  (root / 'alias').write_text(args[2])
elif args[:2] == ['image', 'rm']:
  assert args[-1].startswith('baikal-release:')
  record('cleanup')
  if settings.get('cleanup_fail'):
    sys.exit(1)
else:
  sys.exit(2)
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
      extension.write_text('subjectAltName=DNS:' + host + '\nextendedKeyUsage=serverAuth\n')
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
    command('git', 'config', 'user.name', 'Release Test', cwd=self.repo)
    command('git', 'config', 'user.email', 'release@example.invalid', cwd=self.repo)
    (self.repo / 'scripts').mkdir()
    for name in ('release.sh', 'release.py'):
      shutil.copy2(ROOT / 'scripts' / name, self.repo / 'scripts' / name)
    shutil.copy2(ROOT / 'docker-compose.yml', self.repo / 'docker-compose.yml')
    (self.repo / 'marker').write_text('captured source')
    (self.repo / '.gitignore').write_text('data/\n')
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
                   'if args and args[0] in ("ls-remote", "push"):\n'
                   '  args = [settings["remote"] if arg == settings["origin"] else arg for arg in args]\n'
                   f'os.execv({shutil.which("git")!r}, ["git"] + args)\n')
    git.chmod(0o755)
    self.env = dict(os.environ, HOME=str(self.home), PATH=str(self.bin) + ':' + os.environ['PATH'],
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
                                 'clone_url': test.settings.get('clone_url', test.origin),
                                 'ssh_url': test.settings.get('ssh_url', 'git@localhost:dev/baikal-docker.git')})
        if '/releases/tags/' in self.path:
          if test.settings.get('lookup_status'):
            return self.reply(test.settings['lookup_status'], {})
          return self.reply(200 if test.settings.get('existing_release') else 404, {})
        if '/tags/' in self.path:
          commit = command('git', 'rev-parse', test.tag + '^{}', cwd=test.remote)
          return self.reply(200, {'commit': {'sha': test.settings.get('resolved_commit', commit)}})
        self.reply(500, {})

      def do_POST(self):
        test.requests.append(('POST', self.path))
        test.payload = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        with test.events.open('a') as out:
          out.write(json.dumps({'event': 'post'}) + '\n')
        if test.settings.get('post_fail'):
          return self.reply(500, {'message': TOKEN})
        self.reply(201, {'tag_name': test.settings.get('returned_tag', test.tag),
                         'html_url': test.settings.get('release_url', test.url + '/dev/baikal-docker/releases/1')})

    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(self.certs / (certificate + '.pem'), self.certs / (certificate + '.key'))
    server.socket = context.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    self.addCleanup(server.server_close)
    self.addCleanup(server.shutdown)
    self.url = f'https://localhost:{server.server_port}/forgejo'

  def release(self, tag='v0.1.0', **env):
    self.tag = tag
    (self.home / 'settings.json').write_text(json.dumps(self.settings))
    environment = dict(self.env, **env)
    result = subprocess.run([str(self.repo / 'scripts' / 'release.sh'), tag], cwd=self.base,
                            env=environment, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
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
    return result

  def assert_no_publication(self):
    self.assertEqual(command('git', 'tag', cwd=self.repo), '')
    self.assertEqual(command('git', 'tag', cwd=self.remote), '')
    self.assertIsNone(self.payload)

  def test_success_source_order_payload_and_cleanup(self):
    self.settings['mutate_source'] = True
    (self.repo / 'data').mkdir()
    (self.repo / 'data' / 'ignored').write_text('persistent')
    result = self.release('v0.1.0-rc.1', COMPOSE_FILE='/unrelated', BAIKAL_VERSION='hostile',
                          COMPOSE_PROJECT_NAME='hostile')
    self.assertEqual(result.returncode, 0, result.stderr)
    stages = [r['event'] for r in self.records]
    for before, after in zip(['build', 'inspect', 'alias', 'push', 'post'], ['inspect', 'alias', 'push', 'post', 'cleanup']):
      self.assertLess(stages.index(before), stages.index(after))
    self.assertEqual(next(r['source'] for r in self.records if r['event'] == 'build'), 'captured source')
    self.assertEqual(command('git', 'rev-parse', self.tag + '^{}', cwd=self.remote), self.commit)
    self.assertEqual(command('git', 'cat-file', '-t', self.tag, cwd=self.repo), 'tag')
    self.assertEqual(self.payload['target_commitish'], self.commit)
    self.assertEqual(self.payload['tag_name'], self.tag)
    self.assertTrue(self.payload['prerelease'])
    self.assertFalse(self.payload['draft'])
    self.assertIn(IMAGE_ID, self.payload['body'])
    self.assertIn('baikal-local:0.12.1', self.payload['body'])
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
    self.assertIn('already published', result.stderr)

  def test_published_commit_mismatch(self):
    self.settings['resolved_commit'] = 'b' * 40
    result = self.release()
    self.assertNotEqual(result.returncode, 0)
    self.assertIn('already published', result.stderr)

  def test_cleanup_failure_preserves_success(self):
    self.settings['cleanup_fail'] = True
    result = self.release()
    self.assertEqual(result.returncode, 0, result.stderr)
    self.assertIn('cleanup failed', result.stderr)

  def test_existing_local_tag(self):
    command('git', 'tag', 'v0.1.0', cwd=self.repo)
    result = self.release()
    self.assertIn('exists locally', result.stderr)
    self.assertIsNone(self.payload)

  def test_existing_remote_tag(self):
    command('git', 'push', str(self.remote), 'HEAD:refs/tags/v0.1.0', cwd=self.repo)
    result = self.release()
    self.assertIn('exists remotely', result.stderr)
    self.assertIsNone(self.payload)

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
    self.assertIn('already published', result.stderr)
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


class DestinationTests(unittest.TestCase):
  @classmethod
  def setUpClass(cls):
    spec = importlib.util.spec_from_file_location('release', ROOT / 'scripts' / 'release.py')
    cls.module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cls.module)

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


if __name__ == '__main__':
  unittest.main()
