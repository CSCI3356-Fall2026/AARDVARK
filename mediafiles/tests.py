from io import BytesIO
from unittest.mock import patch
from PIL import Image
from django.test import TestCase,override_settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.exceptions import ValidationError
from django.contrib.auth import get_user_model
from .models import StoredFile
from .storage import DatabaseMediaStorage

@override_settings(STORAGES={'default':{'BACKEND':'mediafiles.storage.DatabaseMediaStorage'},'staticfiles':{'BACKEND':'django.contrib.staticfiles.storage.StaticFilesStorage'}})
class DatabaseMediaTests(TestCase):
    def photo(self):
        output=BytesIO();Image.new('RGB',(100,80),'blue').save(output,format='PNG')
        return ContentFile(output.getvalue(),name='test.png')

    def test_save_open_url_and_new_storage_instance(self):
        name=default_storage.save('events/test.png',self.photo())
        self.assertTrue(DatabaseMediaStorage().exists(name))
        self.assertEqual(DatabaseMediaStorage().open(name).read(),self.photo().read())
        response=self.client.get(default_storage.url(name))
        self.assertEqual(response.status_code,200);self.assertEqual(response['Content-Type'],'image/png')
        self.assertEqual(response.content,self.photo().read())
        self.assertEqual(self.client.head(default_storage.url(name)).status_code,200)
        with patch('django.core.signing.time.time',return_value=99999999999):
            self.assertEqual(self.client.get(default_storage.url(name)).status_code,200)
        url=default_storage.url(name)
        with patch('django.core.signing.time.time',return_value=99999999999):
            self.assertEqual(self.client.get(url).status_code,404)
        self.assertEqual(self.client.get(url+'bad').status_code,404)

    def test_limits_collision_delete(self):
        first=default_storage.save('photo.png',self.photo());second=default_storage.save('photo.png',self.photo())
        self.assertNotEqual(first,second)
        with override_settings(DATABASE_MEDIA_MAX_FILE_BYTES=1):
            with self.assertRaises(ValidationError):default_storage.save('large.png',self.photo())
        with override_settings(DATABASE_MEDIA_MAX_TOTAL_BYTES=1):
            with self.assertRaises(ValidationError):default_storage.save('full.png',self.photo())
        default_storage.delete(first);self.assertFalse(default_storage.exists(first));self.assertTrue(default_storage.exists(second))

    def test_existing_image_fields_use_database_storage(self):
        from accounts.models import Profile
        from marketplace.models import Listing
        from events.models import Event
        from clubs.models import Club
        from communities.models import Community
        from django.utils import timezone
        from datetime import timedelta
        user=get_user_model().objects.create_user('photo-student','photo@bc.edu')
        items=[Profile(user=user),Listing(title='Desk',description='Desk',price=5,category='furniture',seller=user),
               Event(title='Meetup',description='Meet',location='Campus',organizer=user,starts_at=timezone.now()+timedelta(days=5)),
               Club(name='Club',description='Club'),Community(name='Community',description='Community',manager=user)]
        for item in items:
            field=item.photo if hasattr(item,'photo') else item.logo
            field.save('test.png',self.photo(),save=False);item.save()
            self.assertTrue(StoredFile.objects.filter(name=field.name).exists())
            self.assertEqual(self.client.get(field.url).status_code,200)

    def test_event_crop_can_reopen_original_from_database(self):
        from events.forms import EventForm
        from events.models import Event
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.utils import timezone
        from datetime import timedelta
        user=get_user_model().objects.create_user('crop-student','crop@bc.edu')
        local=timezone.localtime(timezone.now()+timedelta(days=5))
        data={'title':'Crop','date':str(local.date()),'time':'15:00','description':'Crop photo','location':'Campus','category':'other'}
        form=EventForm(data,{'photo':SimpleUploadedFile('test.png',self.photo().read(),content_type='image/png')},user=user)
        self.assertTrue(form.is_valid(),form.errors)
        event=form.save(commit=False);event.organizer=user;event.original_photo=form.original_upload;event.save()
        form=EventForm({**data,'crop_x':0,'crop_y':0,'crop_width':50,'crop_height':50},instance=event,user=user)
        self.assertTrue(form.is_valid(),form.errors);form.save();event.refresh_from_db()
        with Image.open(event.photo.open()) as photo:self.assertEqual(photo.size,(50,40))
        with Image.open(event.original_photo.open()) as photo:self.assertEqual(photo.size,(100,80))
