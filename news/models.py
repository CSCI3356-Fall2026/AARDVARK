from django.db import models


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
