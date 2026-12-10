from django.test import TestCase
from django.contrib.auth import get_user_model
from django.urls import reverse
from accounts.models import Major, Profile
from accounts.test_utils import complete_student
from .models import Club, ClubJoinRequest


class ClubDirectoryTests(TestCase):
    def setUp(self):
        self.student = get_user_model().objects.create_user("reader", email="reader@bc.edu")
        major = Major.objects.create(name="Biology")
        Profile.objects.create(user=self.student, class_year=2027).majors.add(major)
        complete_student(self.student)
        self.client.force_login(self.student)
        self.academic = Club.objects.create(name="Campus Coding", description="Software workshops", category="academic", manager=self.student)
        Club.objects.create(name="Campus Music", description="Ensemble", category="arts")
        Club.objects.create(name="Secret Coding", status="pending", category="academic")

    def test_combined_filters_and_unpublished_visibility(self):
        response = self.client.get(reverse("clubs:browse"), {"q": "Campus", "category": "academic"})
        self.assertContains(response, "Campus Coding")
        self.assertNotContains(response, "Campus Music")
        self.assertNotContains(response, "Secret Coding")
        self.assertContains(response, 'name="category" value="academic"')
        response = self.client.get(reverse("clubs:browse"), {"category": "invalid"})
        self.assertContains(response, "Campus Music")

    def test_pending_join_action_and_schedule(self):
        owner = get_user_model().objects.create_user("owner", email="owner@bc.edu")
        self.academic.manager = owner
        self.academic.meeting_schedule = "Weekly"
        self.academic.save()
        response = self.client.get(reverse("clubs:browse"))
        self.assertContains(response, "Request to join")
        self.assertContains(response, "Weekly")
        ClubJoinRequest.objects.create(club=self.academic, student=self.student)
        self.assertContains(self.client.get(reverse("clubs:browse")), "Requested")
