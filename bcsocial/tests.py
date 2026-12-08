import json
import os
import subprocess
import sys
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.db import DatabaseError
from django.test import TestCase, SimpleTestCase
from allauth.socialaccount.models import SocialAccount
from .auth import GoogleSessionBackend


def production_env():
    env=os.environ.copy()
    for key in ['RENDER_EXTERNAL_HOSTNAME','DATABASE_SSLMODE','NEWS_AUTO_REFRESH']:
        env.pop(key,None)
    env.update(DJANGO_SETTINGS_MODULE='bcsocial.settings_production',
        SECRET_KEY='test-only-production-contract-'+'x'*64,
        DATABASE_URL='postgresql://test:test@127.0.0.1:1/bcsocial?connect_timeout=1',
        ALLOWED_HOSTS='bc-social.example.com',CSRF_TRUSTED_ORIGINS='https://bc-social.example.com',
        GOOGLE_CLIENT_ID='test-client',GOOGLE_CLIENT_SECRET='test-secret',
        BC_SOCIAL_DEV_LOGIN='1')
    return env


class ProductionConfigurationTests(SimpleTestCase):
    def run_python(self,code,env=None):
        return subprocess.run([sys.executable,'-c',code],env=env or production_env(),capture_output=True,text=True,cwd=os.path.dirname(os.path.dirname(__file__)))

    def test_production_policy_and_no_local_route(self):
        result=self.run_python('''import django,json
from django.conf import settings
from django.urls import resolve,Resolver404
django.setup()
try:resolve('/dev/login/'); local_route=True
except Resolver404:local_route=False
print(json.dumps({'debug':settings.DEBUG,'local':settings.LOCAL_TEST_LOGIN_ENABLED,'route':local_route,
'backends':settings.AUTHENTICATION_BACKENDS,'engine':settings.DATABASES['default']['ENGINE'],
'secure':settings.SESSION_COOKIE_SECURE and settings.CSRF_COOKIE_SECURE and settings.SECURE_SSL_REDIRECT,
'storage':settings.STORAGES['default']['BACKEND'],'health':resolve('/healthz/').view_name}))''')
        self.assertEqual(result.returncode,0,result.stderr)
        data=json.loads(result.stdout)
        self.assertFalse(data['debug'] or data['local'] or data['route'])
        self.assertEqual(data['backends'],['bcsocial.auth.GoogleSessionBackend'])
        self.assertEqual(data['engine'],'django.db.backends.postgresql')
        self.assertTrue(data['secure']);self.assertEqual(data['health'],'health')
        self.assertEqual(data['storage'],'mediafiles.storage.DatabaseMediaStorage')

    def test_missing_secrets_and_sqlite_fail_closed(self):
        for missing in ['SECRET_KEY','DATABASE_URL','GOOGLE_CLIENT_SECRET']:
            env=production_env();env.pop(missing)
            result=self.run_python('import django;django.setup()',env)
            self.assertNotEqual(result.returncode,0,missing)
        env=production_env();env['DATABASE_URL']='sqlite:///:memory:'
        self.assertNotEqual(self.run_python('import django;django.setup()',env).returncode,0)


class ProductionAuthenticationTests(TestCase):
    def test_no_password_or_local_test_session(self):
        user=get_user_model().objects.create_user('local-test','local@example.invalid','password')
        backend=GoogleSessionBackend()
        self.assertIsNone(backend.authenticate(None,username=user.username,password='password'))
        self.assertIsNone(backend.get_user(user.pk))
        account=SocialAccount.objects.create(user=user,provider='google',uid='prod-auth-qa',extra_data={'email':'student@bc.edu','email_verified':True,'hd':'bc.edu'})
        self.assertEqual(backend.get_user(user.pk),user)
        user.is_staff=True;user.is_superuser=True;user.save()
        self.assertTrue(backend.has_perm(user,'auth.view_user'))
        for invalid in [{'email':'student@gmail.com','email_verified':True,'hd':'gmail.com'},
                        {'email':'student@bc.edu','email_verified':False,'hd':'bc.edu'},
                        {'email':'student@bc.edu','email_verified':True,'hd':'other.edu'}]:
            account.extra_data=invalid;account.save();self.assertIsNone(backend.get_user(user.pk))


class HealthTests(TestCase):
    def test_anonymous_database_health(self):
        self.assertEqual(self.client.get('/healthz/').json(),{'status':'ok'})
        self.assertEqual(self.client.post('/healthz/').status_code,405)

    def test_database_failure_is_generic(self):
        with patch('bcsocial.health.connection.cursor',side_effect=DatabaseError('sensitive details')):
            response=self.client.get('/healthz/')
        self.assertEqual(response.status_code,503)
        self.assertEqual(response.json(),{'status':'unavailable'})
        self.assertNotIn(b'sensitive',response.content)


class StartupMigrationTests(SimpleTestCase):
    def test_lock_migrate_and_unlock(self):
        from django.core.management import call_command
        from unittest.mock import MagicMock
        cursor=MagicMock();cursor.fetchone.return_value=(True,)
        with patch('frontend.management.commands.deploy_migrate.connection') as connection, patch('frontend.management.commands.deploy_migrate.call_command') as migrate:
            connection.vendor='postgresql';connection.cursor.return_value.__enter__.return_value=cursor
            call_command('deploy_migrate',verbosity=0)
            migrate.assert_called_once_with('migrate',interactive=False,verbosity=0)
            self.assertIn('pg_try_advisory_lock',cursor.execute.call_args_list[0].args[0])
            self.assertIn('pg_advisory_unlock',cursor.execute.call_args_list[-1].args[0])

    def test_migration_failure_releases_lock_and_propagates(self):
        from django.core.management import call_command
        from unittest.mock import MagicMock
        cursor=MagicMock();cursor.fetchone.return_value=(True,)
        with patch('frontend.management.commands.deploy_migrate.connection') as connection, patch('frontend.management.commands.deploy_migrate.call_command',side_effect=RuntimeError('migration failed')):
            connection.vendor='postgresql';connection.cursor.return_value.__enter__.return_value=cursor
            with self.assertRaises(RuntimeError):call_command('deploy_migrate',verbosity=0)
            self.assertIn('pg_advisory_unlock',cursor.execute.call_args_list[-1].args[0])

    def test_lock_timeout_never_runs_migrations(self):
        from django.core.management import call_command,CommandError
        from unittest.mock import MagicMock
        cursor=MagicMock();cursor.fetchone.return_value=(False,)
        with patch('frontend.management.commands.deploy_migrate.connection') as connection, patch('frontend.management.commands.deploy_migrate.call_command') as migrate, patch('frontend.management.commands.deploy_migrate.time.monotonic',side_effect=[0,121]):
            connection.vendor='postgresql';connection.cursor.return_value.__enter__.return_value=cursor
            with self.assertRaises(CommandError):call_command('deploy_migrate',verbosity=0)
            migrate.assert_not_called()

    def test_sqlite_rejected(self):
        from django.core.management import call_command,CommandError
        with patch('frontend.management.commands.deploy_migrate.connection') as connection:
            connection.vendor = 'sqlite'
            with self.assertRaises(CommandError):
                call_command('deploy_migrate', verbosity=0)

    def test_start_script_never_starts_server_after_failed_migration(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);log=root/'calls'
            python=root/'python'
            python.write_text('#!/bin/sh\necho "$*" >> "$START_TEST_LOG"\ncase "$*" in *deploy_migrate*) exit 23;; esac\nexit 0\n')
            gunicorn=root/'gunicorn';gunicorn.write_text('#!/bin/sh\necho GUNICORN >> "$START_TEST_LOG"\n')
            python.chmod(0o700);gunicorn.chmod(0o700)
            env=os.environ.copy();env['PATH']=directory+os.pathsep+env['PATH'];env['START_TEST_LOG']=str(log)
            result=subprocess.run(['/bin/bash','start.sh'],cwd=os.path.dirname(os.path.dirname(__file__)),env=env,capture_output=True,text=True)
            self.assertEqual(result.returncode,23)
            self.assertNotIn('GUNICORN',log.read_text())


class ContainerReleaseTests(SimpleTestCase):
    def test_asset_build_does_not_load_dotenv_or_require_production_secrets(self):
        env = os.environ.copy()
        for key in ['SECRET_KEY', 'DATABASE_URL', 'GOOGLE_CLIENT_ID', 'GOOGLE_CLIENT_SECRET']:
            env.pop(key, None)
        env['DJANGO_SETTINGS_MODULE'] = 'bcsocial.settings_build'
        result = subprocess.run([sys.executable, '-c', """from unittest.mock import patch
with patch('dotenv.load_dotenv', side_effect=AssertionError('must not read local secrets')):
    import django
    django.setup()
    from django.conf import settings
    assert not settings.LOCAL_TEST_LOGIN_ENABLED
    assert settings.DATABASES['default']['NAME'] == ':memory:'
    assert settings.STORAGES['staticfiles']['BACKEND'] == 'whitenoise.storage.CompressedManifestStaticFilesStorage'
"""], env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_redeploy_refuses_wrong_workspace_paid_or_wrong_source(self):
        import importlib.util
        from pathlib import Path
        path = Path(__file__).resolve().parent.parent / 'scripts/redeploy-image.py'
        spec = importlib.util.spec_from_file_location('redeploy_image', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        service = {'ownerId': module.WORKSPACE, 'type': 'web_service',
                   'serviceDetails': {'plan': 'free', 'region': 'ohio'},
                   'imagePath': 'ghcr.io/pafos1k/bc-social@sha256:' + 'a' * 64}
        module.validate_service(service)
        for field, value in [('ownerId', 'other'), ('imagePath', 'ghcr.io/pafos1k/bc-social-other:latest')]:
            with self.assertRaises(ValueError):
                module.validate_service(dict(service, **{field: value}))
        for field, value in [('plan', 'starter'), ('region', 'oregon')]:
            modified = dict(service, serviceDetails=dict(service['serviceDetails'], **{field: value}))
            with self.assertRaises(ValueError):
                module.validate_service(modified)


class ProductionNewsRefreshTests(SimpleTestCase):
    def test_production_has_a_news_refresh_path_without_a_paid_scheduler(self):
        code = "import django; django.setup(); from django.conf import settings; assert settings.NEWS_AUTO_REFRESH"
        result = subprocess.run([sys.executable, '-c', code], env=production_env(), capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
