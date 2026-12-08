#!/usr/bin/env bash
set -euo pipefail
# Free Render has no pre-deploy command or shell. Fail before serving on any error.
python manage.py check --deploy --fail-level WARNING
python manage.py deploy_migrate
exec gunicorn bcsocial.wsgi:application --config gunicorn.conf.py
