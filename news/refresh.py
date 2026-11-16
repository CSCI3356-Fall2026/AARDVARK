"""Keeps stories fresh without a scheduled job: opening the News page starts a background refresh
when the last one is older than NEWS_REFRESH_MINUTES. The page never waits for it."""
import logging
import threading
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.db import close_old_connections
from django.utils import timezone

from .feeds import refresh

log = logging.getLogger(__name__)
LAST_REFRESH_KEY = "news:last-refresh"
LOCK_KEY = "news:refreshing"


def last_refreshed():
    return cache.get(LAST_REFRESH_KEY)


def is_refreshing():
    return bool(cache.get(LOCK_KEY))


def refresh_if_stale():
    """Start a background refresh if one is due. Returns True if it started one."""
    if not getattr(settings, "NEWS_AUTO_REFRESH", True):
        return False
    minutes = getattr(settings, "NEWS_REFRESH_MINUTES", 30)
    last = last_refreshed()
    if last and timezone.now() - last < timedelta(minutes=minutes):
        return False
    # cache.add only succeeds for the first caller, so two page views can't start two refreshes.
    if not cache.add(LOCK_KEY, True, timeout=10 * 60):
        return False
    threading.Thread(target=_run, daemon=True, name="news-refresh").start()
    return True


def _run():
    try:
        refresh()
    except Exception:  # A background thread has nobody to report to, so log instead of crashing.
        log.exception("News refresh failed")
    finally:
        cache.set(LAST_REFRESH_KEY, timezone.now(), timeout=None)
        cache.delete(LOCK_KEY)
        close_old_connections()
