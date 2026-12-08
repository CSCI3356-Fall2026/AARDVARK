"""Keeps stories fresh without a scheduled job: opening the News page starts a background refresh
when the last one is older than NEWS_REFRESH_MINUTES. The page never waits for it."""
import logging
import threading
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.db import connections
from django.db.models import Max
from .models import Article
from django.utils import timezone

from .feeds import refresh

log = logging.getLogger(__name__)
LAST_REFRESH_KEY = "news:last-refresh"
LOCK_KEY = "news:refreshing"
RETRY_KEY = "news:retry-after"


def last_refreshed():
    return cache.get(LAST_REFRESH_KEY) or Article.objects.aggregate(latest=Max("fetched_at"))["latest"]


def refresh_failed():
    return bool(cache.get(RETRY_KEY))


def is_refreshing():
    return bool(cache.get(LOCK_KEY))


def refresh_if_stale():
    """Start a background refresh if one is due. Returns True if it started one."""
    if not getattr(settings, "NEWS_AUTO_REFRESH", True):
        return False
    retry_after = cache.get(RETRY_KEY)
    if retry_after and timezone.now() < retry_after:
        return False
    minutes = getattr(settings, "NEWS_REFRESH_MINUTES", 30)
    last = last_refreshed()
    if last and timezone.now() - last < timedelta(minutes=minutes):
        return False
    # cache.add only succeeds for the first caller, so two page views can't start two refreshes.
    if not cache.add(LOCK_KEY, True, timeout=3 * 60):
        return False
    try:
        threading.Thread(target=_run, daemon=True, name="news-refresh").start()
    except RuntimeError:
        cache.delete(LOCK_KEY)
        log.exception("Could not start news refresh")
        return False
    return True


def _run():
    successful = False
    try:
        results = refresh()
        successful = any(isinstance(result, int) for result in results.values())
    except Exception:  # A background thread has nobody to report to, so log instead of crashing.
        log.exception("News refresh failed")
    finally:
        if successful:
            cache.set(LAST_REFRESH_KEY, timezone.now(), timeout=None)
            cache.delete(RETRY_KEY)
        else:
            cache.set(RETRY_KEY, timezone.now() + timedelta(minutes=1), timeout=60)
        cache.delete(LOCK_KEY)
        # This worker owns its thread-local connections; do not leave them open.
        connections.close_all()
