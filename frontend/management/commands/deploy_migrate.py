"""Serialize startup migrations across deploys without requiring paid release jobs."""
import time
from django.core.management import BaseCommand, CommandError, call_command
from django.db import connection

LOCK_ID = 739502183


class Command(BaseCommand):
    help = "Run reviewed PostgreSQL migrations under a session advisory lock."

    def handle(self, *args, **options):
        if connection.vendor != "postgresql":
            raise CommandError("deploy_migrate requires PostgreSQL; use migrate for local SQLite.")
        acquired = False
        deadline = time.monotonic() + 120
        try:
            while not acquired:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_try_advisory_lock(%s)", [LOCK_ID])
                    acquired = cursor.fetchone()[0]
                if not acquired:
                    if time.monotonic() >= deadline:
                        raise CommandError("Timed out waiting for the deployment migration lock; refusing to start.")
                    time.sleep(1)
            call_command("migrate", interactive=False, verbosity=options["verbosity"])
        finally:
            if acquired:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_advisory_unlock(%s)", [LOCK_ID])
