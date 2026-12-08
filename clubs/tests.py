# --- Club application tests ---
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from accounts.models import Major, Profile
from accounts.test_utils import complete_student
from notifications.models import Notification
from clubs.models import Club, ClubMembership

APPLICATION = {
    "name": "Chess Club",
    "description": "Weekly chess",
    "applicant_role": "President",
    "proof_link": "https://example.com/chess",
    "officer_email": "officer@bc.edu",
}


class ClubApplicationTests(TestCase):
    def setUp(self):
        major = Major.objects.create(name="Computer Science")

        def student(username, staff=False):
            user = get_user_model().objects.create_user(username, f"{username}@bc.edu", is_staff=staff,
                                                        first_name=username.title(), last_name="Tester")
            Profile.objects.create(user=user, class_year=2027).majors.add(major)
            complete_student(user)
            return user

        self.applicant = student("applicant")
        self.officer = student("officer")
        self.staff = student("staff", staff=True)
        self.other = student("other")

    def apply(self, **changes):
        self.client.force_login(self.applicant)
        return self.client.post(reverse("clubs:apply"), {**APPLICATION, **changes})

    def club(self):
        return Club.objects.get(name="Chess Club")

    def test_application_is_pending_and_hidden(self):
        self.apply()
        club = self.club()
        self.assertEqual(club.status, Club.Status.PENDING)
        self.assertEqual(club.applicant, self.applicant)
        self.assertIsNone(club.manager)
        self.assertEqual(club.officer_status, Club.OfficerStatus.WAITING)
        self.client.force_login(self.other)
        self.assertNotContains(self.client.get(reverse("clubs:browse")), "Chess Club")
        self.assertEqual(self.client.get(reverse("clubs:detail", args=[club.slug])).status_code, 404)
        self.client.force_login(self.applicant)
        self.assertEqual(self.client.get(reverse("clubs:detail", args=[club.slug])).status_code, 200)

    def test_one_pending_application_per_student(self):
        self.apply()
        response = self.apply(name="Go Club")
        self.assertRedirects(response, reverse("clubs:applications"))
        self.assertEqual(Club.objects.filter(applicant=self.applicant).count(), 1)

    def test_review_is_staff_only(self):
        self.apply()
        slug = self.club().slug
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse("clubs:review")).status_code, 404)
        self.assertEqual(self.client.post(reverse("clubs:approve", args=[slug])).status_code, 404)
        self.assertEqual(self.client.post(reverse("clubs:reject", args=[slug]), {"review_note": "No"}).status_code, 404)
        self.assertEqual(self.club().status, Club.Status.PENDING)
        self.client.force_login(self.staff)
        self.assertContains(self.client.get(reverse("clubs:review")), "Chess Club")

    def test_approve_publishes_and_notifies(self):
        self.apply()
        self.client.force_login(self.staff)
        self.client.post(reverse("clubs:approve", args=[self.club().slug]))
        club = self.club()
        self.assertEqual(club.status, Club.Status.PUBLISHED)
        self.assertEqual(club.manager, self.applicant)
        membership = ClubMembership.objects.get(club=club, user=self.applicant)
        self.assertEqual(membership.role.name, "President")
        self.assertTrue(Notification.objects.filter(recipient=self.applicant, key=f"club-approved:{club.pk}").exists())

    def test_reject_needs_reason_and_notifies(self):
        self.apply()
        self.client.force_login(self.staff)
        slug = self.club().slug
        self.client.post(reverse("clubs:reject", args=[slug]), {"review_note": ""})
        self.assertEqual(self.club().status, Club.Status.PENDING)
        self.client.post(reverse("clubs:reject", args=[slug]), {"review_note": "Proof link is broken"})
        club = self.club()
        self.assertEqual(club.status, Club.Status.REJECTED)
        self.assertEqual(club.review_note, "Proof link is broken")
        self.assertTrue(Notification.objects.filter(recipient=self.applicant, key=f"club-rejected:{club.pk}").exists())

    def test_only_named_officer_can_confirm(self):
        self.apply()
        club = self.club()
        self.assertTrue(Notification.objects.filter(recipient=self.officer, key=f"club-officer:{club.pk}").exists())
        self.assertTrue(Notification.objects.filter(recipient=self.staff, key=f"club-review:{club.pk}").exists())
        url = reverse("clubs:confirm_officer", args=[club.slug])
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(url, {"answer": "yes"}).status_code, 404)
        self.client.force_login(self.officer)
        self.client.post(url, {"answer": "yes"})
        self.assertEqual(self.club().officer_status, Club.OfficerStatus.CONFIRMED)