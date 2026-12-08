#!/usr/bin/env python3
"""Deploy an immutable private image to an existing Free Ohio Render service."""
import getpass
import re
import sys
import time

import requests

WORKSPACE = 'tea-dcah3oflk1mc73a8n6bg'
IMAGE = re.compile(r'ghcr\.io/pafos1k/bc-social@sha256:[0-9a-f]{64}\Z')


def validate_service(service):
    details = service.get('serviceDetails', {})
    owner = service.get('ownerId') or service.get('owner', {}).get('id')
    if owner != WORKSPACE or service.get('type') != 'web_service':
        raise ValueError('Service must be a web service in My Workspace.')
    if details.get('plan') != 'free' or details.get('region') != 'ohio':
        raise ValueError('Refusing to deploy: service must be Free in Ohio.')
    if not re.fullmatch(r'ghcr\.io/pafos1k/bc-social(?::[^/]+|@sha256:[0-9a-f]{64})', service.get('imagePath', '')):
        raise ValueError('Service must already use the private Pafos1k BC Social image.')


def main():
    if len(sys.argv) != 3 or not re.fullmatch(r'srv-[a-z0-9]+', sys.argv[1]) or not IMAGE.fullmatch(sys.argv[2]):
        sys.exit('Usage: .venv/bin/python scripts/redeploy-image.py SERVICE_ID ghcr.io/pafos1k/bc-social@sha256:DIGEST')
    service_id, image = sys.argv[1:]
    key = getpass.getpass('Render API key (hidden): ')
    if not key:
        sys.exit('No key supplied.')
    session = requests.Session()
    session.headers.update(Authorization='Bearer ' + key, Accept='application/json')

    def api(method, path, **kwargs):
        response = session.request(method, 'https://api.render.com/v1' + path, timeout=30, **kwargs)
        if response.status_code >= 400:
            # Do not print request/response bodies, which can contain secrets.
            sys.exit(f'Render request failed (HTTP {response.status_code}). No billing action was taken.')
        return response.json()

    validate_service(api('GET', f'/services/{service_id}'))
    deploy = api('POST', f'/services/{service_id}/deploys', json={'imageUrl': image})
    deploy_id = deploy['id']
    print(f'Deploy requested: {deploy_id}', flush=True)
    deadline = time.monotonic() + 1800
    previous = None
    while time.monotonic() < deadline:
        status = api('GET', f'/services/{service_id}/deploys/{deploy_id}')['status']
        if status != previous:
            print(status, flush=True)
            previous = status
        if status == 'live':
            print('Render reports Live. Verify HTTPS, /healthz/, OAuth, static files and persistent uploads.')
            return
        if status in {'build_failed', 'update_failed', 'pre_deploy_failed', 'canceled', 'deactivated'}:
            sys.exit('Deployment did not go live. Inspect Render logs; existing data was not reset.')
        time.sleep(10)
    sys.exit('Monitoring timed out. Check Render deploy status; do not assume success.')


if __name__ == '__main__':
    try:
        main()
    except (requests.RequestException, ValueError, KeyError):
        sys.exit('Could not safely verify or complete deployment. Inspect dashboard; no secrets were printed.')
