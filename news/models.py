from django.db import models
from django.utils import timezone


class Topic(models.TextChoices):
    ACADEMICS = "academics", "Academics"
    SPORTS = "sports", "Sports"
    CAMPUS_LIFE = "campus_life", "Campus Life"
    LOCAL = "local", "Local"


class Article(models.Model):
    """A story from a credited news source. Students can't post these; they only come from feeds."""

    source = models.CharField(max_length=40, db_index=True, help_text="Key of the feed it came from (see news/sources.py).")
    publisher = models.CharField(max_length=120, help_text="Outlet credited on the card, e.g. The Heights or The Boston Globe.")
    title = models.CharField(max_length=300)
    url = models.URLField(max_length=1000, unique=True)
    summary = models.TextField(blank=True)
    author = models.CharField(max_length=200, blank=True)
    image_url = models.URLField(max_length=1000, blank=True)
    topic = models.CharField(max_length=20, choices=Topic.choices, default=Topic.CAMPUS_LIFE, db_index=True)
    published_at = models.DateTimeField(db_index=True)
    fetched_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-published_at", "-pk"]

    def __str__(self):
        return f"{self.publisher}: {self.title}"

    @property
    def age(self):
        return age_label(self.published_at)


def age_label(moment):
    """Short label for how long ago something was: "just now", "3m ago", "3h ago", "2d ago", then the date."""
    seconds = (timezone.now() - moment).total_seconds()
    if seconds < 60 * 60:
        minutes = int(seconds // 60)
        return f"{minutes}m ago" if minutes > 0 else "just now"
    if seconds < 24 * 60 * 60:
        return f"{int(seconds // 3600)}h ago"
    if seconds < 7 * 24 * 60 * 60:
        return f"{int(seconds // 86400)}d ago"
    local = timezone.localtime(moment)
    return f"{local:%b} {local.day}" if local.year == timezone.localtime().year else f"{local:%b} {local.day}, {local.year}"
