"""Fixtures that deliberately satisfy the real onboarding contract."""
from .models import Profile


def complete_student(user):
    user.first_name = user.first_name.strip() or user.username
    user.last_name = user.last_name.strip() or 'Example'
    user.save(update_fields=['first_name', 'last_name'])
    profile = Profile.objects.get(user=user)
    profile.primary_major = profile.majors.order_by('pk').first()
    profile.save(update_fields=['primary_major'])
    return profile
