#!/usr/bin/env python3
"""Local-only, single-run release worker. Run periodically with the user LaunchAgent."""
import argparse
import contextlib
import fcntl
import getpass
import importlib.util
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

import requests

REPOSITORY = 'https://github.com/CSCI3356-Fall2026/AARDVARK.git'
SERVICE = 'srv-dcai1g97lnhs73bkbqa0'
WORKSPACE = 'tea-dcah3oflk1mc73a8n6bg'
IMAGE_PREFIX = 'ghcr.io/pafos1k/bc-social'


class ReviewRequired(Exception):
    pass


def log(message):
    print(time.strftime('%Y-%m-%d %H:%M:%S') + ' ' + message, flush=True)


def command(args, cwd=None, capture=False):
    return subprocess.run(args, cwd=cwd, check=True, text=True,
                          stdout=subprocess.PIPE if capture else None,
                          stderr=subprocess.PIPE if capture else None).stdout


def git(repo, *args):
    return command(['git', *args], cwd=repo, capture=True).strip()


def write_state(path, state):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(state, indent=2) + '\n')
    temp.chmod(0o600)
    temp.replace(path)


def require_private_file(path):
    stat = path.lstat()
    if path.is_symlink() or stat.st_uid != os.getuid() or stat.st_mode & 0o077:
        raise ReviewRequired('Credential file must be owned by you with permissions 600.')


def check_service(service):
    details = service.get('serviceDetails', {})
    if (service.get('ownerId') != WORKSPACE or service.get('type') != 'web_service'
            or details.get('plan') != 'free' or details.get('region') != 'ohio'
            or service.get('autoDeploy') != 'no'):
        raise ReviewRequired('Render service configuration changed; inspect it before deploying.')
    if not re.fullmatch(r'ghcr\.io/pafos1k/bc-social(?::[^/]+|@sha256:[0-9a-f]{64})', service.get('imagePath', '')):
        raise ReviewRequired('Render source is no longer the expected private image.')


def require_unchanged_migrations(repo, deployed):
    paths = git(repo, 'diff', '--name-only', deployed, 'HEAD').splitlines()
    changed = [p for p in paths if '/migrations/' in p and p.endswith('.py')]
    if changed:
        raise ReviewRequired('Database migration changes need review before release: ' + ', '.join(changed))


def api(session, method, path, **kwargs):
    response = session.request(method, 'https://api.render.com/v1' + path, timeout=45, **kwargs)
    if response.status_code >= 400:
        raise ReviewRequired(f'Render HTTP {response.status_code}; no payment or plan change was attempted.')
    return response.json()


def run_checks(image):
    # No production credentials, ports, host mounts, or database connections in tests.
    code = """import os
os.environ['DJANGO_SETTINGS_MODULE']='bcsocial.settings'
from django.conf import settings
settings.NEWS_AUTO_REFRESH=False
settings.DATABASES={'default':{'ENGINE':'django.db.backends.sqlite3','NAME':':memory:'}}
import django
django.setup()
from django.core.management import call_command
call_command('check')
call_command('makemigrations', check=True, dry_run=True, interactive=False)
call_command('test', interactive=False)
"""
    command(['docker', 'run', '--rm', '--platform', 'linux/amd64', image, 'python', '-c', code])


def publish(checkout, helper, token):
    # Existing reviewed publisher validates private GHCR visibility before and after push.
    previous = Path.cwd()
    try:
        os.chdir(checkout)
        with patch.object(getpass, 'getpass', return_value=token):
            runpy.run_path(str(helper), run_name='__main__')
    finally:
        os.chdir(previous)


def run_release(config, credentials, state, state_path):
    root = Path(config['data_dir'])
    cache = root / 'source.git'
    helpers = Path(__file__).resolve().parent
    if not cache.exists():
        command(['git', 'init', '--bare', str(cache)], capture=True)
        git(cache, 'remote', 'add', 'origin', REPOSITORY)
    if git(cache, 'remote', 'get-url', 'origin') != REPOSITORY:
        raise ReviewRequired('Unexpected source remote; inspect the isolated cache.')
    git(cache, 'fetch', 'origin',
        '+refs/heads/main:refs/remotes/origin/main',
        '+refs/heads/deployment/render:refs/remotes/origin/deployment/render')
    main = git(cache, 'rev-parse', 'refs/remotes/origin/main')
    if main == state['last_main']:
        return
    release = git(cache, 'rev-parse', 'refs/remotes/origin/deployment/render')
    attempt = main + ':' + release
    if state.get('blocked_revision') == attempt:
        return
    if state.get('retry_after', 0) > time.time():
        return
    session = requests.Session()
    session.headers.update(Authorization='Bearer ' + credentials['render_token'], Accept='application/json')
    before = api(session, 'GET', '/services/' + SERVICE)
    check_service(before)
    try:
        command(['docker', 'info'], capture=True)
        with tempfile.TemporaryDirectory(prefix='release-', dir=root) as directory:
            checkout = Path(directory)
            command(['git', 'clone', '--shared', '--no-checkout', str(cache), str(checkout)], capture=True)
            git(checkout, 'checkout', '-b', 'deployment/render', release)
            try:
                git(checkout, '-c', 'user.name=BC Social local deployment',
                    '-c', 'user.email=local-deployment@example.invalid',
                    'merge', '--no-edit', main)
            except subprocess.CalledProcessError:
                raise ReviewRequired('Merge conflict: merge official main into deployment/render manually, review, and push that branch.')
            require_unchanged_migrations(checkout, state['last_deployed'])
            revision = git(checkout, 'rev-parse', 'HEAD')
            # Keep the synthetic merge commit locally for comparison on the next release.
            # This never writes any remote branch.
            git(cache, 'fetch', str(checkout), 'HEAD:refs/local-releases/' + revision)
            log('Building main ' + main[:12] + ' with deployment configuration ' + release[:12])
            command(['bash', str(helpers / 'build-image.sh')], cwd=checkout)
            image = IMAGE_PREFIX + ':' + revision
            try:
                run_checks(image)
            except subprocess.CalledProcessError:
                raise ReviewRequired('Django checks or tests failed; fix the release before retrying.')
            # Avoid publishing a stale build if another main push arrived during tests.
            git(cache, 'fetch', 'origin', '+refs/heads/main:refs/remotes/origin/main')
            if git(cache, 'rev-parse', 'refs/remotes/origin/main') != main:
                log('Newer main arrived; skipping this image and checking again next cycle.')
                return
            current = api(session, 'GET', '/services/' + SERVICE)
            check_service(current)
            if current['imagePath'] != before['imagePath']:
                raise ReviewRequired('Live image changed during build; inspect the other deployment first.')
            try:
                publish(checkout, helpers / 'publish-image.py', credentials['publish_token'])
            except SystemExit:
                raise ReviewRequired('Registry authorization or privacy verification failed; review the publishing token.')
            digest = command(['docker', 'image', 'inspect', '--format', '{{index .RepoDigests 0}}', image], capture=True).strip()
            if not re.fullmatch(r'ghcr\.io/pafos1k/bc-social@sha256:[0-9a-f]{64}', digest):
                raise ReviewRequired('Unexpected published image digest.')
            deploy = api(session, 'POST', '/services/' + SERVICE + '/deploys', json={'imageUrl': digest})
            log('Render deployment ' + deploy['id'])
            deadline = time.monotonic() + 1800
            while time.monotonic() < deadline:
                result = api(session, 'GET', '/services/' + SERVICE + '/deploys/' + deploy['id'])
                if result['status'] == 'live':
                    health = requests.get('https://bc-social.onrender.com/healthz/', timeout=30)
                    if health.status_code != 200 or health.json().get('status') != 'ok':
                        raise ReviewRequired('Deployment is Live but health verification failed; inspect Render.')
                    state.update(last_main=main, last_deployed=revision, image=digest, deploy_id=deploy['id'])
                    state.pop('retry_after', None)
                    state.pop('blocked_revision', None)
                    write_state(state_path, state)
                    log('LIVE: official main ' + main[:12] + ' at https://bc-social.onrender.com')
                    return
                if result['status'] in {'build_failed', 'update_failed', 'pre_deploy_failed', 'canceled', 'deactivated'}:
                    raise ReviewRequired('Render deployment failed: ' + result['status'] + '; inspect logs before retrying.')
                time.sleep(10)
            raise ReviewRequired('Deployment monitoring timed out; inspect Render before retrying.')
    except ReviewRequired as exc:
        state['blocked_revision'] = attempt
        write_state(state_path, state)
        raise
    except (subprocess.CalledProcessError, requests.RequestException):
        state['retry_after'] = time.time() + 1800
        write_state(state_path, state)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True, type=Path)
    parser.add_argument('--retry', action='store_true', help='Retry after reviewing and fixing a blocked release.')
    args = parser.parse_args()
    os.umask(0o077)
    config = json.loads(args.config.read_text())
    root = Path(config['data_dir'])
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (root / 'worker.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        credential_path = Path(config['credentials_file'])
        require_private_file(credential_path)
        credentials = json.loads(credential_path.read_text())
        state_path = root / 'state.json'
        state = json.loads(state_path.read_text())
        if args.retry:
            state.pop('blocked_revision', None)
            state.pop('retry_after', None)
            write_state(state_path, state)
        run_release(config, credentials, state, state_path)


if __name__ == '__main__':
    try:
        main()
    except ReviewRequired as exc:
        log('PAUSED: ' + str(exc))
        sys.exit(2)
    except (subprocess.CalledProcessError, requests.RequestException, OSError, ValueError, KeyError, SystemExit) as exc:
        if isinstance(exc, SystemExit) and exc.code in (None, 0):
            raise
        # External errors/headers can contain secrets: log only the error type.
        log('Update incomplete (' + type(exc).__name__ + '). Check connectivity, Docker, authorization and private logs.')
        sys.exit(1)
