from django.db import models
from django.conf import settings
# Create your models here.

class Major(models.Model):
    name = models.CharField(max_length=100, unique=True)

    def __str__(self):
        return self.name

class Profile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile"
    )
    majors = models.ManyToManyField(Major, blank=True)
    
    def __str__(self):
        return f"Profile of {self.user}"