from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from accounts.models import Major, Profile
from accounts.test_utils import complete_student
from marketplace.models import Listing
from .models import ContentReport, Notification
from .services import inbox


class ContentReportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        major = Major.objects.create(name="Biology")
        for name in ["reporter", "seller", "admin"]:
            user = get_user_model().objects.create_user(name, email=f"{name}@bc.edu",
                                                       is_staff=name == "admin", is_superuser=name == "admin")
            Profile.objects.create(user=user, class_year=2027).majors.add(major)
            complete_student(user)
            setattr(cls, name, user)
        cls.listing = Listing.objects.create(title="Desk", price=10, category="furniture", seller=cls.seller)
        cls.url = reverse("notifications:report", args=["listing", cls.listing.pk])

    def test_report_reaches_private_admin_queue_once(self):
        self.client.force_login(self.reporter)
        self.assertContains(self.client.get(self.listing.get_absolute_url()), self.url)
        for _ in range(2):
            self.assertContains(self.client.post(self.url, {"reason": "scam", "details": "Suspicious listing"}, follow=True), "Report received")
        report = ContentReport.objects.get()
        self.assertEqual(report.details, "Suspicious listing")
        self.assertEqual(Notification.objects.get(report=report).recipient, self.admin)
        admin_url = inbox(self.admin)[0]["url"]
        self.assertNotEqual(self.client.get(admin_url).status_code, 200)
        self.assertFalse(inbox(self.seller))
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(admin_url), "Suspicious listing")

    def test_requires_login_valid_target_and_valid_reason(self):
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.client.force_login(self.seller)
        self.assertEqual(self.client.post(self.url, {"reason": "scam"}).status_code, 404)
        self.client.force_login(self.reporter)
        self.assertEqual(self.client.get(reverse("notifications:report", args=["unknown", 1])).status_code, 404)
        self.assertContains(self.client.post(self.url, {"reason": "invalid"}), "Select a valid choice")
        self.assertFalse(ContentReport.objects.exists())
