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
    CLASS_YEAR_CHOICES = [(year, year) for year in range(2027, 2031)]
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile"
    )
    photo = models.ImageField(upload_to="profile_photos/", blank=True)
    class_year = models.PositiveIntegerField(choices=CLASS_YEAR_CHOICES, null=True, blank=True)
    majors = models.ManyToManyField(Major, blank=True)
    bio = models.TextField(max_length=500, blank=True)
    interests = models.ManyToManyField(InterestTag, blank=True)
    @property
    def is_complete(self):
        return self.class_year is not None and self.majors.exists()
    
    def __str__(self):
        return f"Profile of {self.user}"