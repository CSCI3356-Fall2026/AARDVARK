#!/usr/bin/env python3
"""Interactive local authorization and installation; no credentials enter Git."""
import getpass
import importlib.util
import json
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys

import requests

LABEL = 'edu.bc.bcsocial.autodeploy'
LIVE_RELEASE = '21aae58f76d357ef7d45945cdf4d94d3afe7d84d'
SOURCE = Path(__file__).resolve().parent


def save(path, data):
    temp = path.with_suffix('.tmp')
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as out:
        json.dump(data, out, indent=2)
        out.write('\n')
    temp.replace(path)


def main():
    os.umask(0o077)
    domain = 'gui/' + str(os.getuid())
    result = subprocess.run(['launchctl', 'print', domain + '/' + LABEL], capture_output=True)
    if result.returncode == 0:
        sys.exit('Local automation is already installed. Stop the existing worker before reinstalling.')
    config_dir = Path.home() / '.config/bc-social-auto-deploy'
    data = Path.home() / '.local/share/bc-social-auto-deploy'
    for directory in [config_dir, data]:
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        if directory.is_symlink() or directory.stat().st_uid != os.getuid():
            sys.exit('Unsafe local automation directory.')
        directory.chmod(0o700)
    print('Enable automatic updates from official AARDVARK main while this Mac is awake.')
    print('Publishing and Render API tokens will be stored outside Git in an owner-only local file.')
    print('Merge conflicts, test failures, and database migration changes pause deployment.')
    token = getpass.getpass('GitHub CLASSIC publishing token (write:packages + read:packages; hidden): ').strip()
    response = requests.get('https://api.github.com/user', headers={'Authorization': 'Bearer ' + token}, timeout=30)
    scopes = response.headers.get('X-OAuth-Scopes', '').replace(' ', '').split(',')
    if (response.status_code != 200 or response.json().get('login', '').lower() != 'pafos1k'
            or 'write:packages' not in scopes):
        sys.exit('Use a Pafos1k classic token with write:packages. Nothing installed.')
    saved_key = Path('/tmp/bc-social-private-auth/render.token')
    key = saved_key.read_text().strip() if saved_key.is_file() else getpass.getpass('Render API key (hidden): ').strip()
    response = requests.get('https://api.render.com/v1/services/srv-dcai1g97lnhs73bkbqa0',
                            headers={'Authorization': 'Bearer ' + key}, timeout=30)
    if response.status_code != 200:
        sys.exit('Render key could not be verified. Nothing installed.')
    spec = importlib.util.spec_from_file_location('bc_auto', SOURCE / 'auto-deploy.py')
    worker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(worker)
    worker.check_service(response.json())
    # Verify normal private repository access before registering a background task.
    subprocess.run(['git', 'ls-remote', '--exit-code', worker.REPOSITORY, 'refs/heads/main'],
                   check=True, stdout=subprocess.DEVNULL)
    subprocess.run(['docker', 'info'], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for name in ['auto-deploy.py', 'build-image.sh', 'publish-image.py']:
        shutil.copyfile(SOURCE / name, data / name)
        (data / name).chmod(0o700)
    credentials = config_dir / 'credentials.json'
    save(credentials, {'publish_token': token, 'render_token': key})
    config = config_dir / 'config.json'
    save(config, {'data_dir': str(data), 'credentials_file': str(credentials)})
    state = data / 'state.json'
    if not state.exists():
        # Do not falsely claim unseen teammate commits were deployed: anchor to the
        # source commit of the image actually running in Render.
        main = subprocess.check_output(['git', 'merge-base', LIVE_RELEASE, 'origin/main'],
                                       text=True, cwd=SOURCE.parent).strip()
        save(state, {'last_main': main, 'last_deployed': LIVE_RELEASE,
                     'image': response.json()['imagePath']})
    agents = Path.home() / 'Library/LaunchAgents'
    agents.mkdir(parents=True, exist_ok=True)
    plist = agents / (LABEL + '.plist')
    if plist.exists():
        sys.exit('LaunchAgent file already exists; review it before overwriting. Credentials saved locally; no job started.')
    payload = {
        'Label': LABEL,
        'ProgramArguments': [sys.executable, str(data / 'auto-deploy.py'), '--config', str(config)],
        'RunAtLoad': True,
        'StartInterval': 120,
        'ProcessType': 'Background',
        'EnvironmentVariables': {'PATH': '/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin'},
        'StandardOutPath': str(data / 'worker.log'),
        'StandardErrorPath': str(data / 'worker.log'),
    }
    with plist.open('wb') as out:
        plistlib.dump(payload, out)
    plist.chmod(0o600)
    subprocess.run(['launchctl', 'bootstrap', domain, str(plist)], check=True)
    saved_key.unlink(missing_ok=True)
    print('ENABLED: checks official main every 2 minutes while logged in and awake.')
    print('Keep Docker/Colima running. No GitHub Actions or remote branch writes are used.')
    print('Private status log:', data / 'worker.log')
    print('Credentials:', credentials, '(600, outside all repositories)')


if __name__ == '__main__':
    try:
        main()
    except (requests.RequestException, subprocess.CalledProcessError, OSError, ValueError, KeyError):
        sys.exit('Setup could not complete. No credentials were printed; inspect local configuration before retrying.')
