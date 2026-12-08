from accounts.test_utils import complete_student
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import Major, Profile
from .models import Event, RSVP


class EventTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = get_user_model().objects.create_user('organizer', 'organizer@bc.edu')
        cls.student = get_user_model().objects.create_user('student', 'student@bc.edu')
        major = Major.objects.create(name='Computer Science')
        for user in (cls.owner, cls.student):
            profile = Profile.objects.create(user=user, class_year=2027)
            profile.majors.add(major)
            complete_student(profile.user)

    def setUp(self):
        self.client.force_login(self.owner)
        self.start = (timezone.now() + timedelta(days=3)).replace(second=0, microsecond=0)
        self.event = Event.objects.create(title='Study session', starts_at=self.start,
            location='Gasson Hall 100', description='Prepare for exams.', organizer=self.owner, category='academic')
        local = timezone.localtime(self.start)
        self.data = {'title': 'New gathering', 'date': str(local.date()), 'time': local.strftime('%H:%M'),
                     'location': 'Conte Forum', 'description': 'Meet other students.', 'category': 'social'}

    def url(self, name):
        return reverse('events:' + name, args=[self.event.pk])

    def test_create_and_detail(self):
        response = self.client.post(reverse('events:create'), {**self.data, 'organizer': self.student.pk})
        event = Event.objects.get(title='New gathering')
        self.assertRedirects(response, event.get_absolute_url())
        self.assertEqual(event.organizer, self.owner)
        self.assertEqual(event.starts_at, self.start)
        response = self.client.get(event.get_absolute_url())
        self.assertContains(response, 'Meet other students.')
        self.assertContains(response, '0 going')

    def test_home_feed_shows_top_five_events_news_and_people(self):
        from news.tests import make_article
        for n in range(7):
            Event.objects.create(title=f'Later event {n}', starts_at=self.start + timedelta(days=n + 1),
                location='Gasson', description='x', organizer=self.owner, category='social')
            make_article(title=f'Story {n}', url=f'https://example.com/{n}', published_at=timezone.now() - timedelta(hours=n))
        response = self.client.get(reverse('home'))
        self.assertEqual(len(response.context['today']), 5)
        self.assertContains(response, 'Study session')
        self.assertNotContains(response, 'Later event 6')
        self.assertContains(response, '8</b> upcoming')
        self.assertEqual([a.title for a in response.context['news']], [f'Story {n}' for n in range(5)])
        self.assertContains(response, 'People you may know')
        self.assertContains(response, reverse('connections:send', args=[self.student.pk]))

    def test_map_pin_saved_and_shown_on_home(self):
        self.client.post(reverse('events:create'), {**self.data, 'map_x': '62.3', 'map_y': '74'})
        event = Event.objects.get(title='New gathering')
        self.assertEqual((event.map_x, event.map_y), (62.3, 74))
        response = self.client.get(reverse('home'))
        self.assertContains(response, '--x: 62.30%; --y: 74.00%')
        self.assertEqual(len(response.context['pins']), 1)  # The unpinned study session stays off the map.
        self.assertContains(self.client.get(event.get_absolute_url()), 'Where on campus')
        self.assertNotContains(self.client.get(self.url('detail')), 'Where on campus')

    def test_invalid_map_pin_is_rejected(self):
        for bad in ({'map_x': '50'}, {'map_x': '150', 'map_y': '50'}, {'map_x': '-1', 'map_y': '50'}, {'map_x': 'x', 'map_y': '5'}):
            with self.subTest(bad=bad):
                self.client.post(reverse('events:create'), {**self.data, **bad})
                self.assertFalse(Event.objects.filter(title='New gathering').exists())

    def test_invalid_dates_and_required_fields(self):
        for bad in ({'title': ' '}, {'location': ''}, {'description': ''}, {'date': 'invalid'},
                    {'time': '25:00'}, {'category': 'bad'}, {'date': '2020-01-01'},
                    {'date': '2027-03-14', 'time': '02:30'}):
            with self.subTest(bad=bad):
                response = self.client.post(reverse('events:create'), {**self.data, **bad})
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context['form'].errors)
        self.assertEqual(Event.objects.count(), 1)

    def test_owner_edit_delete_and_permissions(self):
        self.client.force_login(self.student)
        for name in ('edit', 'delete'):
            for method in (self.client.get, self.client.post):
                self.assertEqual(method(self.url(name), self.data if method == self.client.post else {}).status_code, 404)
        self.client.force_login(self.owner)
        self.assertRedirects(self.client.post(self.url('edit'), self.data), self.event.get_absolute_url())
        self.event.refresh_from_db()
        self.assertEqual(self.event.title, self.data['title'])
        self.assertEqual(self.client.get(self.url('delete')).status_code, 200)
        self.assertTrue(Event.objects.filter(pk=self.event.pk).exists())
        RSVP.objects.create(event=self.event, student=self.student)
        self.assertRedirects(self.client.post(self.url('delete')), reverse('events:index'))
        self.assertFalse(RSVP.objects.exists())

    def test_rsvp_idempotent_and_cancel_only_own_record(self):
        RSVP.objects.create(event=self.event, student=self.owner)
        self.client.force_login(self.student)
        for _ in range(2):
            self.assertRedirects(self.client.post(self.url('rsvp')), self.event.get_absolute_url())
        self.assertEqual(self.event.rsvps.count(), 2)
        self.assertContains(self.client.get(self.event.get_absolute_url()), '2 going')
        with self.assertRaises(IntegrityError), transaction.atomic():
            RSVP.objects.create(event=self.event, student=self.student)
        for _ in range(2):
            self.client.post(self.url('cancel_rsvp'))
        self.assertEqual(self.event.rsvps.get().student, self.owner)
        for name in ('rsvp', 'cancel_rsvp'):
            self.assertEqual(self.client.get(self.url(name)).status_code, 405)

    def test_past_event_does_not_accept_new_rsvp(self):
        self.event.starts_at = timezone.now() - timedelta(days=1)
        self.event.save()
        self.client.post(self.url('rsvp'))
        self.assertFalse(self.event.rsvps.exists())

    def test_browse_tabs_and_host_search(self):
        past = Event.objects.create(title='Previous gathering', starts_at=timezone.now() - timedelta(days=1),
            location='Gasson', description='Past event', organizer=self.owner)
        attended = Event.objects.create(title='Joined gathering', starts_at=self.start + timedelta(days=1),
            location='Fulton', description='Upcoming event', organizer=self.student)
        RSVP.objects.create(event=attended, student=self.owner)
        index = reverse('events:index')
        self.assertEqual(set(self.client.get(index).context['events']), {self.event, attended})
        self.assertEqual(list(self.client.get(index, {'tab': 'past'}).context['events']), [past])
        self.assertEqual(set(self.client.get(index, {'tab': 'my'}).context['events']), {self.event, attended, past})
        self.assertEqual(list(self.client.get(index, {'q': self.student.username}).context['events']), [attended])
        self.assertContains(self.client.get(index), 'Search events, hosts, or keywords...')
        self.assertContains(self.client.get(index, {'tab': 'past'}), 'Past events')

    def test_browse_relative_dates_and_custom_dates(self):
        index = reverse('events:index')
        event_day = timezone.localtime(self.event.starts_at).date()
        with patch('events.views.timezone.localdate', return_value=event_day):
            self.assertEqual(list(self.client.get(index, {'when': 'today'}).context['events']), [self.event])
            self.assertEqual(list(self.client.get(index, {'when': 'week'}).context['events']), [self.event])
        custom = self.client.get(index, {'when': 'custom'})
        self.assertContains(custom, 'Custom date range')
        self.assertContains(custom, 'Choose at least one date for your custom range.')
        self.assertTrue(custom.context['show_custom_dates'])

    def test_date_presets_clear_stale_custom_range(self):
        index = reverse('events:index')
        stale = {'date_from': '2031-01-01', 'date_to': '2031-01-02'}
        response = self.client.get(index, {**stale, 'when': ''})
        self.assertEqual(list(response.context['events']), [self.event])
        self.assertFalse(response.context['show_custom_dates'])
        self.assertFalse(response.context['filters'].errors)
        event_day = timezone.localtime(self.event.starts_at).date()
        with patch('events.views.timezone.localdate', return_value=event_day):
            response = self.client.get(index, {**stale, 'when': 'today'})
            self.assertEqual(list(response.context['events']), [self.event])
        custom = self.client.get(index, {**stale, 'when': 'custom'})
        self.assertEqual(list(custom.context['events']), [])
        self.assertTrue(custom.context['show_custom_dates'])
        self.assertNotContains(response, '<option value="title"', html=False)

    def test_filters_sort_and_invalid_range(self):
        other = Event.objects.create(title='Arts night', starts_at=self.start + timedelta(days=2),
            location='Stokes Hall', description='Painting together', organizer=self.student, category='arts')
        index = reverse('events:index')
        for params, expected in [({'q':'exams'}, [self.event]), ({'q':'Stokes'}, [other]),
                ({'category':'arts'}, [other]), ({'sort':'latest'}, [other, self.event]),
                ({'sort':'title'}, [self.event, other]),
                ({'date_from': str(timezone.localtime(other.starts_at).date()), 'date_to': str(timezone.localtime(other.starts_at).date())}, [other])]:
            self.assertEqual(list(self.client.get(index, params).context['events']), expected)
        response = self.client.get(index, {'date_from':'2030-02-02', 'date_to':'2030-01-01'})
        self.assertTrue(response.context['filters'].errors)
        self.assertEqual(list(response.context['events']), [])
        self.assertContains(self.client.get(index, {'q':'absent'}), 'No events found.')

    def test_home_and_global_search_use_real_events(self):
        past = Event.objects.create(title='Past meeting', starts_at=timezone.now()-timedelta(days=1),
            location='Conte Forum', description='Already happened', organizer=self.owner, map_x=60, map_y=70)
        self.event.map_x, self.event.map_y = 46.6, 64
        self.event.save()
        response = self.client.get(reverse('home'))
        self.assertContains(response, self.event.get_absolute_url())
        self.assertNotContains(response, past.title)
        self.assertEqual(len(response.context['pins']), 1)
        response = self.client.get(reverse('search'), {'q':'Study session'})
        self.assertContains(response, self.event.get_absolute_url())

    def test_authentication_and_csrf(self):
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.owner)
        routes = [reverse('events:create')] + [self.url(n) for n in ('edit','delete','rsvp','cancel_rsvp')]
        for url in routes:
            self.assertEqual(csrf.post(url, self.data).status_code, 403)
        self.client.logout()
        for url in routes:
            self.assertEqual(self.client.post(url, self.data).status_code, 302)
        self.assertTrue(Event.objects.filter(pk=self.event.pk).exists())

    def test_event_pages_escape_content(self):
        self.event.title = '<script>alert(1)</script>'
        self.event.save()
        for url in (reverse('events:index'), reverse('events:create'), self.event.get_absolute_url(), self.url('edit'), self.url('delete')):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertNotContains(response, '<script>alert(1)</script>')
        self.assertContains(self.client.get(self.event.get_absolute_url()), '&lt;script&gt;')

    def test_cover_upload_display_replace_keep_and_clear(self):
        from io import BytesIO
        from tempfile import TemporaryDirectory
        from PIL import Image
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import override_settings

        def photo():
            output = BytesIO()
            Image.new('RGB', (30, 20), 'blue').save(output, format='PNG')
            return SimpleUploadedFile('cover.png', output.getvalue(), content_type='image/png')

        with TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            response = self.client.post(reverse('events:create'), {**self.data, 'photo': photo()})
            event = Event.objects.get(title=self.data['title'])
            self.assertRedirects(response, event.get_absolute_url())
            self.assertTrue(event.photo.storage.exists(event.photo.name))
            self.assertTrue(event.photo.name.startswith('events/'))
            edit = reverse('events:edit', args=[event.pk])
            for url in (reverse('events:index'), event.get_absolute_url(), edit):
                self.assertContains(self.client.get(url), event.photo.url)
            original = event.photo.name
            self.client.post(edit, self.data)
            event.refresh_from_db()
            self.assertEqual(event.photo.name, original)
            self.client.post(edit, {**self.data, 'photo': photo()})
            event.refresh_from_db()
            self.assertNotEqual(event.photo.name, original)
            self.client.force_login(self.student)
            self.assertEqual(self.client.post(edit, {**self.data, 'photo-clear': 'on'}).status_code, 404)
            self.client.force_login(self.owner)
            self.client.post(edit, {**self.data, 'photo-clear': 'on'})
            event.refresh_from_db()
            self.assertFalse(event.photo)

    def test_invalid_cover_uploads(self):
        from io import BytesIO
        from PIL import Image
        from django.core.files.uploadedfile import SimpleUploadedFile
        from .forms import EventForm

        def image_file(fmt, size=(10, 10)):
            output = BytesIO()
            Image.new('RGB', size).save(output, format=fmt)
            return SimpleUploadedFile('cover.' + fmt.lower(), output.getvalue())

        oversized = image_file('PNG')
        oversized.size = 5 * 1024 * 1024 + 1
        for upload in (SimpleUploadedFile('fake.png', b'not an image'), image_file('GIF'),
                       oversized, image_file('PNG', (5000, 4100))):
            form = EventForm(self.data, {'photo': upload})
            self.assertFalse(form.is_valid())
            self.assertIn('photo', form.errors)
        for fmt in ('JPEG', 'PNG', 'WEBP'):
            form = EventForm(self.data, {'photo': image_file(fmt)})
            self.assertTrue(form.is_valid(), form.errors)


    def test_crop_upload_and_existing_photo(self):
        from io import BytesIO
        from tempfile import TemporaryDirectory
        from PIL import Image
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import override_settings
        output = BytesIO()
        Image.new("RGB", (200, 100), "blue").save(output, format="PNG")
        crop = {"crop_x": 25, "crop_y": 10, "crop_width": 50, "crop_height": 80}
        with TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            self.client.post(reverse("events:create"), {**self.data, **crop,
                "photo": SimpleUploadedFile("cover.png", output.getvalue(), content_type="image/png")})
            event = Event.objects.get(title=self.data["title"])
            with event.photo.open() as photo, Image.open(photo) as image:
                self.assertEqual(image.size, (100, 80))
            self.client.post(reverse("events:edit", args=[event.pk]), {**self.data,
                "crop_x": 0, "crop_y": 0, "crop_width": 50, "crop_height": 50})
            event.refresh_from_db()
            with event.photo.open() as photo, Image.open(photo) as image:
                self.assertEqual(image.size, (100, 50))
            self.client.post(reverse("events:edit", args=[event.pk]), {**self.data,
                "crop_x": 0, "crop_y": 0, "crop_width": 100, "crop_height": 100})
            event.refresh_from_db()
            with event.photo.open() as photo, Image.open(photo) as image:
                self.assertEqual(image.size, (200, 100))
            with event.original_photo.open() as photo, Image.open(photo) as image:
                self.assertEqual(image.size, (200, 100))

    def test_invalid_crop_is_rejected(self):
        from .forms import EventForm
        for crop in ({"crop_x": 1}, {"crop_x": -1, "crop_y": 0, "crop_width": 50, "crop_height": 50},
                     {"crop_x": 90, "crop_y": 0, "crop_width": 50, "crop_height": 50},
                     {"crop_x": 0, "crop_y": 0, "crop_width": 50, "crop_height": 50}):
            self.assertFalse(EventForm({**self.data, **crop}).is_valid())
