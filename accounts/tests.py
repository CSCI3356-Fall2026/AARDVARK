from io import BytesIO
from tempfile import TemporaryDirectory

from PIL import Image
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import resolve

from .models import Profile
from .views import profile_edit


class ProfileIntegrationTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("profile-qa", "profile-qa@bc.edu")
        self.client.force_login(self.user)

    def test_incomplete_profile_can_load_edit_form_and_current_shell(self):
        self.assertEqual(resolve("/profile/edit/").func, profile_edit)
        self.assertRedirects(self.client.get("/home/"), "/profile/edit/")
        response = self.client.get("/profile/edit/")
        self.assertTemplateUsed(response, "accounts/profile_edit.html")
        self.assertTemplateUsed(response, "core/base.html")
        self.assertContains(response, '/static/core/css/styles.css?v=theme-8')
        self.assertContains(response, '/static/vendor/bootstrap/bootstrap.min.css')
        for field in ('id="profile-form"', 'name="photo"', 'name="class_year"',
                      'id="add-major"', 'id="interest-tags"', 'id="id_photo"', 'for="id_photo"'):
            self.assertContains(response, field)

    def test_profile_completion_saves_fields_and_unlocks_app(self):
        image = BytesIO()
        Image.new("RGB", (20, 20), "white").save(image, format="PNG")
        with TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            response = self.client.post("/profile/edit/", {
                "first_name": "Profile", "last_name": "Student", "primary_major": "Computer Science", "class_year": "2027", "majors": ["Computer Science"],
                "interests": ["Music", "Cycling"], "bio": "Student profile",
                "photo": SimpleUploadedFile("photo.png", image.getvalue(), content_type="image/png"),
            })
            self.assertRedirects(response, "/home/")
            profile = Profile.objects.get(user=self.user)
            self.assertTrue(profile.is_complete)
            self.assertTrue(profile.photo.storage.exists(profile.photo.name))
            self.assertEqual(profile.class_year, 2027)
            self.assertEqual(profile.bio, "Student profile")
            self.assertSetEqual(set(profile.interests.values_list("name", flat=True)), {"Music", "Cycling"})
            for url in ("/home/", "/marketplace/", "/profile/", "/profile/edit/"):
                self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_invalid_completion_keeps_user_on_edit_page(self):
        response = self.client.post("/profile/edit/", {"first_name": "Profile", "last_name": "Student", "primary_major": "Computer Science", "class_year": "2027", "majors": ["Invalid major"]})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Only official BC majors and minors are allowed.")
        self.assertFalse(Profile.objects.get(user=self.user).is_complete)
        self.assertRedirects(self.client.get("/marketplace/"), "/profile/edit/")

    def test_minors_school_pronouns_saved_and_shown(self):
        response = self.client.post("/profile/edit/", {
            "first_name": "Profile", "last_name": "Student", "primary_major": "Computer Science", "class_year": "2032", "majors": ["Computer Science"], "minors": ["Economics", "Computer Science", "Fake"],
            "school": "csom", "pronouns": "  they/them ",
        })
        self.assertContains(response, "Only official BC majors and minors are allowed.")
        self.client.post("/profile/edit/", {
            "first_name": "Profile", "last_name": "Student", "primary_major": "Computer Science", "class_year": "2032", "majors": ["Computer Science"], "minors": ["Economics", "Computer Science"],
            "school": "csom", "pronouns": "  they/them ",
        })
        profile = Profile.objects.get(user=self.user)
        self.assertEqual((profile.class_year, profile.school, profile.pronouns), (2032, "csom", "they/them"))
        self.assertEqual(list(profile.minors.values_list("name", flat=True)), ["Economics"])  # A major can't also be a minor.
        page = self.client.get("/profile/")
        for text in ("Carroll School of Management", "they/them", "Economics"):
            self.assertContains(page, text)
        self.assertContains(self.client.get("/home/"), "Class of 2032 · Computer Science · Minor in Economics")

    def test_bad_school_and_year_rejected(self):
        for bad in ({"school": "harvard"}, {"first_name": "Profile", "last_name": "Student", "primary_major": "Computer Science", "class_year": "2050"}):
            with self.subTest(bad=bad):
                response = self.client.post("/profile/edit/", {"first_name": "Profile", "last_name": "Student", "primary_major": "Computer Science", "class_year": "2027", "majors": ["Computer Science"], **bad})
                self.assertEqual(response.status_code, 200)
                self.assertFalse(Profile.objects.get(user=self.user).is_complete)
