from django.db import models
from django.conf import settings
from django.utils.text import slugify
# Create your models here.

# Addresses the communities app will use for its own pages, so no community can take them
RESERVED_SLUGS = {"browse", "create"}


class Community(models.Model):
    """A single community. Anyone can join, the creator manages it."""

    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=120, unique=True, blank=True,
                            help_text="Used in the URL, e.g. /community/a24-film-fans/. Filled in from the name.")
    description = models.TextField(max_length=1000)
    logo = models.ImageField(upload_to="community_logos/", blank=True)
    manager = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="managed_communities",
        help_text="The student who can edit this community. Gives no access to the site admin.",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "communities"

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = self._unique_slug()
        super().save(*args, **kwargs)

    def _unique_slug(self):
        """A slug from the name that no other community or page address uses."""
        base = slugify(self.name)[:110] or "community"
        slug, n = base, 2
        while slug in RESERVED_SLUGS or Community.objects.filter(slug=slug).exclude(pk=self.pk).exists():
            slug = f"{base}-{n}"
            n += 1
        return slug

    def is_manager(self, user):
        return user.is_authenticated and self.manager_id == user.id


class CommunityMembership(models.Model):
    """One student in one community."""

    community = models.ForeignKey(Community, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="community_memberships")
    is_admin = models.BooleanField(default=False)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["joined_at"]
        constraints = [
            models.UniqueConstraint(fields=["community", "user"], name="unique_community_membership"),
        ]

    def __str__(self):
        return f"{self.user} in {self.community}"

    @property
    def title(self):
        return "Owner" if self.community.manager_id == self.user_id else "Admin" if self.is_admin else "Member"
