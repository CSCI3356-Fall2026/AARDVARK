from pathlib import Path
from uuid import uuid4
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.urls import reverse
from django.utils import timezone


def event_photo_path(instance, filename):
    return f"events/{uuid4().hex}{Path(filename).suffix.lower()}"


class Event(models.Model):
    class Category(models.TextChoices):
        ACADEMIC = "academic", "Academic"
        SOCIAL = "social", "Social"
        SPORTS = "sports", "Sports"
        ARTS = "arts", "Arts & culture"
        OTHER = "other", "Other"

    title = models.CharField(max_length=160)
    starts_at = models.DateTimeField(db_index=True)
    location = models.CharField(max_length=200)
    description = models.TextField(max_length=2000)
    category = models.CharField(max_length=20, choices=Category.choices, default=Category.OTHER)
    organizer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="organized_events")
    photo = models.ImageField(upload_to=event_photo_path, blank=True)
    original_photo = models.ImageField(upload_to=event_photo_path, blank=True)
    # Where the organizer dropped the pin, as % of the campus map image (core/images/campus_plan.png).
    map_x = models.FloatField(null=True, blank=True, validators=[MinValueValidator(0), MaxValueValidator(100)])
    map_y = models.FloatField(null=True, blank=True, validators=[MinValueValidator(0), MaxValueValidator(100)])
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["starts_at", "pk"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("events:detail", args=[self.pk])

    @property
    def organizer_name(self):
        return self.organizer.get_full_name() or self.organizer.email or self.organizer.get_username()

    @property
    def has_started(self):
        return self.starts_at <= timezone.now()


class RSVP(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="rsvps")
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="event_rsvps")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["event", "student"], name="unique_event_student_rsvp")]
