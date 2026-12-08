"""One eligibility rule for all student discovery queries."""
from django.contrib.auth import get_user_model
from .constants import MAJORS
from .models import Profile


def completed_students(queryset=None):
    if queryset is None:
        queryset = get_user_model().objects.all()
    return (queryset.filter(is_active=True,
                           profile__class_year__in=dict(Profile.CLASS_YEAR_CHOICES),
                           profile__primary_major__name__in=MAJORS,
                           first_name__regex=r"\S", last_name__regex=r"\S"))
