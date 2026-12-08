from django.db import models
from django.conf import settings
# Create your models here.

class Major(models.Model):
    name = models.CharField(max_length=100, unique=True)

    def __str__(self):
        return self.name

class InterestTag(models.Model):
    name = models.CharField(max_length=100, unique=True)

    def __str__(self):
        return self.name

class Profile(models.Model):
    # Undergrads through 2030 plus grad and professional students finishing later.
    CLASS_YEAR_CHOICES = [(year, year) for year in range(2026, 2035)]

    class School(models.TextChoices):
        MCAS = "mcas", "Morrissey College of Arts and Sciences"
        CSOM = "csom", "Carroll School of Management"
        LYNCH = "lynch", "Lynch School of Education and Human Development"
        CONNELL = "connell", "Connell School of Nursing"
        WOODS = "woods", "Woods College of Advancing Studies"
        GRAD = "grad", "Graduate or professional school"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile"
    )
    photo = models.ImageField(upload_to="profile_photos/", blank=True)
    class_year = models.PositiveIntegerField(choices=CLASS_YEAR_CHOICES, null=True, blank=True)
    majors = models.ManyToManyField(Major, blank=True)
    primary_major = models.ForeignKey(Major, null=True, blank=True, on_delete=models.SET_NULL,
                                      related_name="primary_profiles")
    minors = models.ManyToManyField(Major, blank=True, related_name="minor_profiles")
    school = models.CharField(max_length=20, choices=School.choices, blank=True)
    pronouns = models.CharField(max_length=40, blank=True)
    bio = models.TextField(max_length=500, blank=True)
    interests = models.ManyToManyField(InterestTag, blank=True)
    @property
    def is_complete(self):
        from .constants import MAJORS
        return bool(self.user.first_name.strip() and self.user.last_name.strip()
                    and self.class_year in dict(self.CLASS_YEAR_CHOICES)
                    and self.primary_major_id and self.primary_major.name in MAJORS)
    
    def __str__(self):
        return f"Profile of {self.user}"
