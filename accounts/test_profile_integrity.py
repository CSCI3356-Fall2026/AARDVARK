import re
from tempfile import TemporaryDirectory
from django.test import TestCase, override_settings
from django.urls import reverse
from .test_onboarding import student
from .models import InterestTag
from lostfound.tests import photo_upload


class ProfileIntegrityTests(TestCase):
    def setUp(self):
        self.enterContext(override_settings(MEDIA_ROOT=self.enterContext(TemporaryDirectory())))
        self.user = student('Integrity')
        self.client.force_login(self.user)
        self.data = {'first_name': 'Alex', 'last_name': 'Integrity', 'class_year': 2027, 'primary_major': 'Computer Science'}

    def test_unchanged_form_round_trip_preserves_all_ten_interests(self):
        profile = self.user.profile
        for n in range(10):
            profile.interests.add(InterestTag.objects.create(name=f'Interest {n}'))
        response = self.client.get(reverse('accounts:edit'))
        interests = re.findall(r'name="interests" value="([^"]+)"', response.content.decode())
        self.assertEqual(len(interests), 10)
        self.client.post(reverse('accounts:edit'), {**self.data, 'interests': interests})
        self.assertEqual(profile.interests.count(), 10)

    def test_remove_photo_and_new_upload_takes_precedence(self):
        self.client.post(reverse('accounts:edit'), {**self.data, 'photo': photo_upload()})
        self.user.profile.refresh_from_db()
        self.assertTrue(self.user.profile.photo)
        self.assertContains(self.client.get(reverse('accounts:edit')), 'Remove profile photo')
        self.client.post(reverse('accounts:edit'), {**self.data, 'remove_photo': 'on'})
        self.user.profile.refresh_from_db(); self.assertFalse(self.user.profile.photo)
        self.client.post(reverse('accounts:edit'), {**self.data, 'remove_photo': 'on', 'photo': photo_upload()})
        self.user.profile.refresh_from_db(); self.assertTrue(self.user.profile.photo)
