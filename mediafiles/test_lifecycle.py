from datetime import timedelta
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import transaction
from django.test import TestCase, override_settings
from django.utils import timezone
from accounts.test_onboarding import student
from events.models import Event
from .models import StoredFile


@override_settings(STORAGES={'default': {'BACKEND':'mediafiles.storage.DatabaseMediaStorage'}, 'staticfiles': {'BACKEND':'django.contrib.staticfiles.storage.StaticFilesStorage'}})
class ImageLifecycleTests(TestCase):
    def setUp(self):
        self.user = student('Images')

    def event(self):
        return Event.objects.create(title='Images', description='Photos', location='Campus', organizer=self.user, starts_at=timezone.now()+timedelta(days=2))

    def test_event_delete_releases_both_images_after_commit(self):
        event = self.event()
        event.photo.save('cover.png', ContentFile(b'cover'))
        event.original_photo.save('original.png', ContentFile(b'original'))
        names = [event.photo.name, event.original_photo.name]
        with self.captureOnCommitCallbacks(execute=True):
            event.delete()
            self.assertEqual(StoredFile.objects.filter(name__in=names).count(), 2)
        self.assertFalse(StoredFile.objects.filter(name__in=names).exists())

    def test_shared_image_retained_until_last_reference_removed(self):
        profile = self.user.profile
        profile.photo.save('shared.png', ContentFile(b'shared'))
        name = profile.photo.name
        event = self.event(); event.photo = name; event.save()
        with self.captureOnCommitCallbacks(execute=True):
            profile.photo = ''; profile.save()
        self.assertTrue(default_storage.exists(name))
        with self.captureOnCommitCallbacks(execute=True):
            event.delete()
        self.assertFalse(default_storage.exists(name))

    def test_replacement_releases_old_image_but_rollback_keeps_original(self):
        profile = self.user.profile
        profile.photo.save('old.png', ContentFile(b'old')); old = profile.photo.name
        with self.captureOnCommitCallbacks(execute=True):
            try:
                with transaction.atomic():
                    profile.photo = ''; profile.save()
                    raise ValueError('Rollback')
            except ValueError:
                pass
        self.assertTrue(default_storage.exists(old))
        profile.refresh_from_db()
        with self.captureOnCommitCallbacks(execute=True):
            profile.photo.save('new.png', ContentFile(b'new'))
        self.assertFalse(default_storage.exists(old))
        self.assertTrue(default_storage.exists(profile.photo.name))

    def test_event_storage_limit_does_not_leave_partial_uploads(self):
        from django.urls import reverse
        from lostfound.tests import photo_upload
        self.client.force_login(self.user)
        day = (timezone.localdate()+timedelta(days=3)).isoformat()
        # One encoded image fits, but its preserved original would exceed the quota.
        with override_settings(DATABASE_MEDIA_MAX_TOTAL_BYTES=100):
            response = self.client.post(reverse('events:create'), {
                'title':'Quota event', 'description':'Quota', 'location':'Campus', 'category':'other',
                'date':day, 'time':'15:00', 'audience':'all', 'photo':photo_upload(),
            })
        self.assertEqual(response.status_code, 413)
        self.assertFalse(Event.objects.filter(title='Quota event').exists())
        self.assertFalse(StoredFile.objects.exists())
