from pathlib import Path
from uuid import uuid4
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.urls import reverse
from django.utils import timezone


def event_photo_path(instance, filename):
    return f"events/{uuid4().hex}{Path(filename).suffix.lower()}"

class EventQuerySet(models.QuerySet):
    def visible_to(self, user):
        """Public events, plus members-only events of groups the user belongs to, plus their own."""
        from clubs.models import ClubMembership
        from communities.models import CommunityMembership
        club_ids = ClubMembership.objects.filter(user=user).values("club_id")
        community_ids = CommunityMembership.objects.filter(user=user).values("community_id")
        return self.filter(
            models.Q(members_only=False)
            | models.Q(organizer=user)
            | models.Q(club_id__in=club_ids)
            | models.Q(community_id__in=community_ids)
        )

    def upcoming(self):
        return self.filter(starts_at__gt=timezone.now()).order_by("starts_at", "pk")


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
    club = models.ForeignKey("clubs.Club", null=True, blank=True, on_delete=models.CASCADE, related_name="events")
    community = models.ForeignKey("communities.Community", null=True, blank=True, on_delete=models.CASCADE, related_name="events")
    members_only = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = EventQuerySet.as_manager()

    class Meta:
        ordering = ["starts_at", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=~(models.Q(club__isnull=False) & models.Q(community__isnull=False)),
                name="event_one_host_at_most",
            ),
            models.CheckConstraint(
                condition=models.Q(members_only=False) | models.Q(club__isnull=False) | models.Q(community__isnull=False),
                name="event_members_only_needs_host",
            ),
        ]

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

    @property
    def host(self):
        return self.club or self.community

    @property
    def host_name(self):
        return self.host.name if self.host else self.organizer_name


class RSVP(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="rsvps")
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="event_rsvps")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["event", "student"], name="unique_event_student_rsvp")]
