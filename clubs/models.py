from django.db import models
from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils.text import slugify
# Create your models here.
class Club(models.Model):
    """An Official BC Organization. Created by developers, managed by a set Club Manager."""
    name = models.CharField(max_length=150, unique=True)
    slug = models.SlugField(max_length=150, unique=True, blank=True, help_text="Used in the URL, filled in from the name.")
    description = models.TextField(max_length=1000)
    logo = models.ImageField(upload_to="club_logos/", blank=True)
    founded_year = models.PositiveIntegerField(null=True, blank=True)
    contact_email = models.EmailField(blank=True)
    contact_link = models.URLField(blank=True, help_text="Link to Website or Social Media")
    join_info = models.TextField(max_length=1000, blank=True, help_text="Information about how to join the club, application or interest form, etc.")
    join_link = models.URLField(blank=True, help_text="Optional link to application or interest form")
    manager = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="managed_clubs", help_text="The one student account that can add members, set titles, and edit this club")
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        ordering = ["name"]
   
    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)
        if self.manager_id:
            ClubMember.objects.get_or_create(club=self, user_id=self.manager_id)

    def is_manager(self, user):
        return user.is_authenticated and self.manager_id == user.id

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
        return self.role.name if self.role else "Member"
