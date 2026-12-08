"""Safety tests use temporary Git repositories and mocked external services."""
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

spec = importlib.util.spec_from_file_location('auto_deploy', Path(__file__).with_name('auto-deploy.py'))
worker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(worker)


def service():
    return {'ownerId': worker.WORKSPACE, 'type': 'web_service', 'autoDeploy': 'no',
            'imagePath': worker.IMAGE_PREFIX + '@sha256:' + 'a' * 64,
            'serviceDetails': {'plan': 'free', 'region': 'ohio'}}


class ReleaseSafetyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = self.root / 'official'
        self.source.mkdir()
        worker.command(['git', 'init', '-b', 'main'], cwd=self.source, capture=True)
        worker.git(self.source, 'config', 'user.name', 'Fixture')
        worker.git(self.source, 'config', 'user.email', 'fixture@example.invalid')
        (self.source / 'example.py').write_text('base\n')
        worker.git(self.source, 'add', '.')
        worker.git(self.source, 'commit', '-m', 'base')
        self.base = worker.git(self.source, 'rev-parse', 'HEAD')
        worker.git(self.source, 'branch', 'deployment/render')
        self.data = self.root / 'data'
        self.data.mkdir()
        self.state = {'last_main': self.base, 'last_deployed': self.base}
        self.state_path = self.data / 'state.json'
        worker.write_state(self.state_path, self.state)
        self.config = {'data_dir': str(self.data)}
        self.creds = {'render_token': 'fixture-only', 'publish_token': 'fixture-only'}
        self.actual_command = worker.command
        self.operations = []

    def tearDown(self):
        self.temp.cleanup()

    def update(self, path='example.py', text='updated\n'):
        p = self.source / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        worker.git(self.source, 'add', '.')
        worker.git(self.source, 'commit', '-m', 'teammate update')
        return worker.git(self.source, 'rev-parse', 'HEAD')

    def command(self, args, **kwargs):
        self.operations.append(args)
        if args[0] == 'docker':
            if args[1:3] == ['image', 'inspect']:
                return worker.IMAGE_PREFIX + '@sha256:' + 'b' * 64
            return ''
        if args[0] == 'bash':
            return ''
        return self.actual_command(args, **kwargs)

    def api(self, session, method, path, **kwargs):
        if method == 'POST':
            self.operations.append(['RENDER_DEPLOY'])
            return {'id': 'fixture-deploy'}
        if path.endswith('/fixture-deploy'):
            return {'status': 'live'}
        return service()

    def run_release(self, checks):
        health = Mock(status_code=200)
        health.json.return_value = {'status': 'ok'}
        with patch.object(worker, 'REPOSITORY', str(self.source)), \
             patch.object(worker, 'command', side_effect=self.command), \
             patch.object(worker, 'api', side_effect=self.api), \
             patch.object(worker, 'run_checks', checks), \
             patch.object(worker, 'publish') as publish, \
             patch.object(worker.requests, 'get', return_value=health):
            try:
                worker.run_release(self.config, self.creds, self.state, self.state_path)
            finally:
                self.published = publish.called

    def test_success_deploys_only_after_checks_and_preserves_official_checkout(self):
        newest = self.update()
        checks = Mock()
        self.run_release(checks)
        checks.assert_called_once()
        self.assertTrue(self.published)
        self.assertIn(['RENDER_DEPLOY'], self.operations)
        self.assertEqual(self.state['last_main'], newest)
        self.assertEqual(worker.git(self.source, 'rev-parse', 'HEAD'), newest)
        self.assertEqual(worker.git(self.source, 'branch', '--show-current'), 'main')
        self.assertFalse(any(args[0] == 'git' and 'push' in args for args in self.operations))

    def test_failed_tests_never_publish_or_deploy(self):
        self.update()
        with self.assertRaises(worker.ReviewRequired):
            self.run_release(Mock(side_effect=subprocess.CalledProcessError(1, ['tests'])))
        self.assertFalse(self.published)
        self.assertNotIn(['RENDER_DEPLOY'], self.operations)
        self.assertIn('blocked_revision', json.loads(self.state_path.read_text()))
        self.assertEqual(self.state['last_main'], self.base)

    def test_new_migration_requires_review_before_build(self):
        self.update('events/migrations/9999_fixture.py', '# needs review\n')
        checks = Mock()
        with self.assertRaises(worker.ReviewRequired):
            self.run_release(checks)
        checks.assert_not_called()
        self.assertFalse(self.published)
        self.assertFalse(any(args[0] == 'bash' for args in self.operations))

    def test_conflict_never_changes_official_checkout_or_publishes(self):
        worker.git(self.source, 'checkout', 'deployment/render')
        self.update(text='deployment version\n')
        worker.git(self.source, 'checkout', 'main')
        newest = self.update(text='incompatible teammate version\n')
        with self.assertRaises(worker.ReviewRequired):
            self.run_release(Mock())
        self.assertFalse(self.published)
        self.assertEqual(worker.git(self.source, 'rev-parse', 'HEAD'), newest)
        self.assertEqual(worker.git(self.source, 'status', '--porcelain'), '')

    def test_no_new_main_never_builds_or_deploys(self):
        checks = Mock()
        self.run_release(checks)
        checks.assert_not_called()
        self.assertFalse(self.published)
        self.assertNotIn(['RENDER_DEPLOY'], self.operations)

    def test_only_free_expected_workspace_service_is_allowed(self):
        worker.check_service(service())
        for field, value in [('ownerId', 'other'), ('autoDeploy', 'yes'), ('imagePath', 'public/image:latest')]:
            with self.assertRaises(worker.ReviewRequired):
                worker.check_service(dict(service(), **{field: value}))
        changed = service()
        changed['serviceDetails']['plan'] = 'starter'
        with self.assertRaises(worker.ReviewRequired):
            worker.check_service(changed)

    def test_container_checks_initialize_django_before_management_commands(self):
        import sys
        import types
        initialized = []
        called = []
        def management(name, **kwargs):
            if not initialized:
                raise RuntimeError("Django apps are not loaded")
            called.append(name)
        settings = types.SimpleNamespace()
        modules = {
            'django': types.SimpleNamespace(setup=lambda: initialized.append(True)),
            'django.conf': types.SimpleNamespace(settings=settings),
            'django.core.management': types.SimpleNamespace(call_command=management),
        }
        with patch.object(worker, 'command') as command:
            worker.run_checks('fixture-image')
        code = command.call_args.args[0][-1]
        with patch.dict(sys.modules, modules), patch.dict(worker.os.environ):
            exec(code, {})
        self.assertEqual(called, ['check', 'makemigrations', 'test'])
        self.assertEqual(settings.DATABASES['default']['NAME'], ':memory:')

    def test_credentials_require_private_permissions(self):
        p = self.root / 'credentials.json'
        p.write_text('{}')
        p.chmod(0o600)
        worker.require_private_file(p)
        p.chmod(0o644)
        with self.assertRaises(worker.ReviewRequired):
            worker.require_private_file(p)


if __name__ == '__main__':
    unittest.main()
