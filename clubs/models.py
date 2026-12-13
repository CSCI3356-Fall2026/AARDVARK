from django.db import models
from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils.text import slugify
# Create your models here.

from django.db.models import Q

RESERVED_SLUGS = {"browse", "apply", "applications", "review"}

class ClubQuerySet(models.QuerySet):
    def published(self):
        return self.filter(status=Club.Status.PUBLISHED)

class Club(models.Model):
    """An Official BC Organization. Created by developers, managed by a set Club Manager."""
    class Status(models.TextChoices):
        PENDING = "pending", "Under review"
        PUBLISHED = "published", "Published"
        REJECTED = "rejected", "Rejected"

    class OfficerStatus(models.TextChoices):
        NONE = "", "Not requested"
        WAITING = "waiting", "Waiting for confirmation"
        CONFIRMED = "confirmed", "Confirmed"
        DECLINED = "declined", "Declined"

    class Category(models.TextChoices):
        ACADEMIC = "academic", "Academic"
        ARTS = "arts", "Arts & Culture"
        SPORTS = "sports", "Sports & Recreation"
        SERVICE = "service", "Service"
        PROFESSIONAL = "professional", "Professional"
        OTHER = "other", "Other"

    category = models.CharField(max_length=16, choices=Category.choices, default=Category.OTHER, blank=True)
    meeting_schedule = models.CharField(max_length=60, blank=True, help_text="For example, Weekly or Monthly. Leave blank if there is no regular schedule.")
    name = models.CharField(max_length=150, unique=True)
    slug = models.SlugField(max_length=150, unique=True, blank=True, help_text="Used in the URL, filled in from the name.")
    description = models.TextField(max_length=1000)
    banner = models.ImageField(upload_to="club_banners/", blank=True)
    logo = models.ImageField(upload_to="club_logos/", blank=True)
    founded_year = models.PositiveIntegerField(null=True, blank=True)
    contact_email = models.EmailField(blank=True)
    contact_link = models.URLField(blank=True, help_text="Link to Website or Social Media")
    join_info = models.TextField(max_length=1000, blank=True, help_text="Information about how to join the club, application or interest form, etc.")
    join_link = models.URLField(blank=True, help_text="Optional link to application or interest form")
    manager = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="managed_clubs", help_text="The one student account that can add members, set titles, and edit this club")
    created_at = models.DateTimeField(auto_now_add=True)

    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PUBLISHED, db_index=True)
    applicant = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                  related_name="club_applications")
    applicant_role = models.CharField(max_length=60, blank=True, help_text="The applicant's role, e.g. President")
    proof_link = models.URLField(blank=True, help_text="Link proving the club exists, e.g. its official BC listing")
    officer_email = models.EmailField(blank=True, help_text="Optional second officer or advisor who can confirm")
    officer_status = models.CharField(max_length=10, choices=OfficerStatus.choices, blank=True)
    review_note = models.TextField(max_length=1000, blank=True, help_text="Shown to the applicant if rejected")
    submitted_at = models.DateTimeField(null=True, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="reviewed_clubs")
    objects = ClubQuerySet.as_manager()

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["applicant"], condition=Q(status="pending"),
                                    name="one_pending_club_application"),
        ]
   
    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug or self.slug in RESERVED_SLUGS:
            self.slug = self._unique_slug()
        super().save(*args, **kwargs)

    def _unique_slug(self):
        base = slugify(self.name)[:140] or "club"
        slug, n = base, 2
        while slug in RESERVED_SLUGS or Club.objects.filter(slug=slug).exclude(pk=self.pk).exists():
            slug = f"{base}-{n}"
            n += 1
        return slug

    def is_manager(self, user):
        return user.is_authenticated and self.manager_id == user.id

    @property
    def is_published(self):
        return self.status == self.Status.PUBLISHED

    def can_view(self, user):
        """Published clubs are public; pending or rejected ones only to their applicant and staff."""
        return self.is_published or (user.is_authenticated and (user.is_staff or self.applicant_id == user.id))

class ClubRole(models.Model):
    """A title within one club, such as President."""
    club = models.ForeignKey(Club, on_delete=models.CASCADE, related_name="roles")
    name = models.CharField(max_length=100)
    order = models.PositiveIntegerField(default=0, help_text="Lower numbers show first on e-board.")

    class Meta:
        ordering = ["order", "name"]
        constraints = [
            models.UniqueConstraint(fields=["club", "name"], name="unique_role_per_club"),
        ]

    def __str__(self):
        return f"{self.name} ({self.club.name})"

class ClubMembership(models.Model):
    """One student in one club."""
    club = models.ForeignKey(Club, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="club_memberships")
    role = models.ForeignKey(ClubRole, null=True, blank=True, on_delete=models.SET_NULL, related_name="memberships")
    is_admin = models.BooleanField(default=False)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["joined_at"]
        constraints = [
            models.UniqueConstraint(fields=["club", "user"], name="unique_club_membership"),
        ]

    def __str__(self):
        return f"{self.user} in {self.club}"

    def clean(self):
        if self.role_id and self.club_id and self.role.club_id != self.club_id:
            raise ValidationError({"role": "That role belongs to a different club."})

    @property
    def title(self):
        return "Owner" if self.club.manager_id == self.user_id else "Admin" if self.is_admin else self.role.name if self.role else "Member"


class ClubJoinRequest(models.Model):
    """A membership request, separate from an application to register a club."""
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        DECLINED = "declined", "Declined"
        CANCELED = "canceled", "Canceled"

    club = models.ForeignKey(Club, on_delete=models.CASCADE, related_name="join_requests")
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="club_join_requests")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at", "pk"]
        constraints = [models.UniqueConstraint(fields=["club", "student"], name="unique_club_join_request")]


class MemberInvitation(models.Model):
    club = models.ForeignKey(Club, null=True, blank=True, on_delete=models.CASCADE)
    community = models.ForeignKey("communities.Community", null=True, blank=True, on_delete=models.CASCADE)
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="sent_member_invitations")
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="member_invitations")
    status = models.CharField(max_length=10, choices=[("pending", "Pending"), ("accepted", "Accepted"), ("declined", "Declined"), ("canceled", "Canceled")], default="pending")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=(Q(club__isnull=False, community__isnull=True) | Q(club__isnull=True, community__isnull=False)), name="invitation_one_group"),
            models.UniqueConstraint(fields=["club", "recipient"], name="one_club_invitation"),
            models.UniqueConstraint(fields=["community", "recipient"], name="one_community_invitation"),
        ]
