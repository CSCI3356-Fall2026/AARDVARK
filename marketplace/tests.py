from accounts.test_utils import complete_student
from datetime import timedelta
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import Major, Profile

from . import messaging
from .forms import ListingForm
from .models import Listing, MarketplaceConversation, MarketplaceMessage


def photo_upload(name="photo.png", image_format="PNG"):
    output = BytesIO()
    Image.new("RGB", (20, 20), "white").save(output, image_format)
    return SimpleUploadedFile(name, output.getvalue(), content_type=f"image/{image_format.lower()}")


class MarketplaceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.seller = User.objects.create_user("seller", "seller@bc.edu", first_name="Seller")
        cls.buyer = User.objects.create_user("buyer", "buyer@bc.edu", first_name="Buyer")
        cls.outsider = User.objects.create_user("outsider", "outsider@bc.edu")
        major = Major.objects.create(name="Computer Science")
        for user in (cls.seller, cls.buyer, cls.outsider):
            profile = Profile.objects.create(user=user, class_year=2027)
            profile.majors.add(major)
            complete_student(profile.user)

    def setUp(self):
        self.media = TemporaryDirectory()
        self.addCleanup(self.media.cleanup)
        settings = override_settings(MEDIA_ROOT=self.media.name)
        settings.enable()
        self.addCleanup(settings.disable)
        self.client.force_login(self.seller)
        self.data = {"title": "Mini fridge", "description": "Barely used. Pickup on campus.", "price": "40.00", "category": "electronics"}
        self.listing = Listing.objects.create(seller=self.seller, **self.data)

    def url(self, action, listing=None):
        return reverse(f"marketplace:{action}", args=[(listing or self.listing).pk])

    def create_thread(self, buyer=None, listing=None):
        return messaging.contact_listing(listing_id=(listing or self.listing).pk, buyer=buyer or self.buyer)

    def test_create_persists_actual_user_and_ignores_forged_seller_status(self):
        data = {**self.data, "seller": self.outsider.pk, "status": "sold"}
        response = self.client.post(reverse("marketplace:create"), data)
        listing = Listing.objects.latest("pk")
        self.assertRedirects(response, listing.get_absolute_url())
        self.assertEqual(listing.seller, self.seller)
        self.assertEqual(listing.status, "available")
        self.assertEqual(listing.price, Decimal("40.00"))
        self.assertTrue(listing.created_at and listing.updated_at)
        self.assertContains(self.client.get(reverse("marketplace:index")), listing.get_absolute_url())

    def test_invalid_listings_show_errors_without_saving(self):
        invalid = [{"title": " "}, {"description": " "}, {"price": "-0.01"}, {"price": "not money"}, {"price": "1.001"}, {"price": "100000000.00"}, {"category": "not-a-category"}, {"category": ""}]
        for changes in invalid:
            with self.subTest(changes=changes):
                response = self.client.post(reverse("marketplace:create"), {**self.data, **changes})
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "role=\"alert\"")
                self.assertEqual(Listing.objects.count(), 1)
        response = self.client.post(reverse("marketplace:create"), {})
        self.assertContains(response, "role=\"alert\"")

    def test_zero_price_is_valid(self):
        response = self.client.post(reverse("marketplace:create"), {**self.data, "price": "0"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Listing.objects.latest("pk").price, 0)

    def test_database_rejects_negative_price(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Listing.objects.create(seller=self.seller, **{**self.data, "price": "-1"})

    def test_photo_is_optional_and_placeholder_is_shown(self):
        response = self.client.get(self.url("detail"))
        self.assertContains(response, "No photo")

    def test_valid_photo_saved_with_safe_name_and_shown(self):
        response = self.client.post(reverse("marketplace:create"), {**self.data, "photo": photo_upload("untrusted.png")})
        self.assertEqual(response.status_code, 302)
        listing = Listing.objects.latest("pk")
        self.assertTrue(Path(listing.photo.path).exists())
        self.assertTrue(listing.photo.name.startswith("marketplace/"))
        self.assertTrue(listing.photo.name.endswith(".png"))
        self.assertNotIn("untrusted", listing.photo.name)
        self.assertContains(self.client.get(listing.get_absolute_url()), listing.photo.url)
        with Image.open(listing.photo.path) as image:
            self.assertEqual(image.format, "PNG")

    def test_fake_and_disallowed_images_rejected(self):
        for upload in [SimpleUploadedFile("fake.png", b"not an image", "image/png"), photo_upload("animated.gif", "GIF"), photo_upload("untrusted.html"), SimpleUploadedFile("bad.svg", b'<svg onload="alert(1)"></svg>', "image/svg+xml")]:
            with self.subTest(name=upload.name):
                response = self.client.post(reverse("marketplace:create"), {**self.data, "photo": upload})
                self.assertIn("photo", response.context["form"].errors)
                self.assertEqual(Listing.objects.count(), 1)

    def test_oversized_image_is_rejected(self):
        # Valid image structure with excessive trailing bytes still exceeds upload cap.
        image = photo_upload()
        upload = SimpleUploadedFile("large.png", image.read() + b"0" * (5 * 1024 * 1024), "image/png")
        form = ListingForm(self.data, {"photo": upload})
        self.assertFalse(form.is_valid())
        self.assertIn("5 MB", str(form.errors))

    def test_pixel_limit_is_enforced(self):
        with patch("marketplace.forms.MAX_PHOTO_PIXELS", 100):
            form = ListingForm(self.data, {"photo": photo_upload()})
            self.assertFalse(form.is_valid())
            self.assertIn("megapixels", str(form.errors))

    def test_browse_only_available_and_searches_description(self):
        sold = Listing.objects.create(seller=self.seller, **{**self.data, "title": "Sold item", "status": "sold"})
        response = self.client.get(reverse("marketplace:index"))
        self.assertEqual(list(response.context["listings"]), [self.listing])
        response = self.client.get(reverse("marketplace:index"), {"q": "CAMPUS"})
        self.assertEqual(list(response.context["listings"]), [self.listing])
        response = self.client.get(reverse("marketplace:index"), {"q": "sold item"})
        self.assertEqual(list(response.context["listings"]), [])
        self.assertEqual(self.client.get(sold.get_absolute_url()).status_code, 200)

    def test_category_price_and_sort_filters(self):
        cheap = Listing.objects.create(seller=self.seller, **{**self.data, "title": "Book", "category": "books", "price": 10})
        expensive = Listing.objects.create(seller=self.seller, **{**self.data, "title": "Monitor", "price": 90})
        Listing.objects.filter(pk=cheap.pk).update(created_at=timezone.now() - timedelta(days=4))
        cases = [
            ({"category": "books"}, [cheap]),
            ({"min_price": "40", "max_price": "40"}, [self.listing]),
            ({"category": "electronics", "min_price": "50", "max_price": "100"}, [expensive]),
            ({"sort": "price_asc"}, [cheap, self.listing, expensive]),
            ({"sort": "price_desc"}, [expensive, self.listing, cheap]),
            ({"sort": "oldest"}, [cheap, self.listing, expensive]),
            ({"sort": "newest"}, [expensive, self.listing, cheap]),
        ]
        for query, expected in cases:
            with self.subTest(query=query):
                response = self.client.get(reverse("marketplace:index"), query)
                self.assertEqual(list(response.context["listings"]), expected)

    def test_invalid_filters_report_errors_and_no_results(self):
        for query in [{"min_price": "90", "max_price": "10"}, {"min_price": "oops"}, {"max_price": "-1"}, {"category": "unknown"}, {"sort": "seller__password"}]:
            with self.subTest(query=query):
                response = self.client.get(reverse("marketplace:index"), query)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "role=\"alert\"")
                self.assertFalse(response.context["listings"])

    def test_empty_state_and_pagination(self):
        self.assertContains(self.client.get(reverse("marketplace:index"), {"q": "no match"}), "No listings found")
        Listing.objects.bulk_create([Listing(seller=self.seller, **{**self.data, "title": f"Fridge {i}"}) for i in range(13)])
        response = self.client.get(reverse("marketplace:index"), {"page": "2", "q": "fridge"})
        self.assertEqual(len(response.context["listings"]), 2)
        self.assertContains(response, "q=fridge&amp;page=1")

    def test_details_use_specific_listing_and_escape_content(self):
        self.listing.title = '<script>alert("x")</script>'
        self.listing.save()
        response = self.client.get(self.url("detail"))
        self.assertContains(response, "&lt;script&gt;")
        self.assertContains(response, "Seller")
        self.assertContains(response, "Electronics")
        self.assertContains(response, "$40.00")
        self.assertContains(response, self.listing.description)
        self.assertEqual(self.client.get(reverse("marketplace:detail", args=[99999])).status_code, 404)

    def test_edit_own_listing_and_no_status_or_seller_mass_assignment(self):
        response = self.client.post(self.url("edit"), {**self.data, "title": "Updated fridge", "price": "25.00", "seller": self.buyer.pk, "status": "sold"})
        self.assertRedirects(response, self.listing.get_absolute_url())
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.title, "Updated fridge")
        self.assertEqual(self.listing.price, Decimal("25.00"))
        self.assertEqual(self.listing.seller, self.seller)
        self.assertEqual(self.listing.status, "available")

    def test_edit_can_keep_replace_and_clear_photo(self):
        self.client.post(self.url("edit"), {**self.data, "photo": photo_upload()})
        self.listing.refresh_from_db()
        original = self.listing.photo.name
        self.client.post(self.url("edit"), self.data)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.photo.name, original)
        self.client.post(self.url("edit"), {**self.data, "photo": photo_upload()})
        self.listing.refresh_from_db()
        self.assertNotEqual(self.listing.photo.name, original)
        self.client.post(self.url("edit"), {**self.data, "photo-clear": "on"})
        self.listing.refresh_from_db()
        self.assertFalse(self.listing.photo)

    def test_other_users_cannot_edit_delete_or_mark_sold(self):
        self.client.force_login(self.buyer)
        for action in ["edit", "delete", "sold"]:
            with self.subTest(action=action):
                self.assertEqual(self.client.post(self.url(action), self.data).status_code, 404)
        for action in ["edit", "delete"]:
            self.assertEqual(self.client.get(self.url(action)).status_code, 404)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, "available")

    def test_delete_requires_post_confirmation(self):
        self.assertEqual(self.client.get(self.url("delete")).status_code, 200)
        self.assertTrue(Listing.objects.filter(pk=self.listing.pk).exists())
        response = self.client.post(self.url("delete"))
        self.assertRedirects(response, reverse("marketplace:mine"))
        self.assertFalse(Listing.objects.filter(pk=self.listing.pk).exists())

    def test_mark_sold_only_post_and_removes_from_default_browse(self):
        self.assertEqual(self.client.get(self.url("sold")).status_code, 405)
        self.client.post(self.url("sold"))
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, "sold")
        self.assertEqual(list(self.client.get(reverse("marketplace:index")).context["listings"]), [])
        self.assertContains(self.client.get(reverse("marketplace:mine")), "Sold")

    def test_my_listings_only_shows_owner(self):
        other = Listing.objects.create(seller=self.buyer, **{**self.data, "title": "Other user's listing"})
        response = self.client.get(reverse("marketplace:mine"))
        self.assertEqual(list(response.context["listings"]), [self.listing])
        self.assertNotContains(response, other.title)

    def test_authentication_required_for_all_marketplace_views(self):
        thread = self.create_thread()
        self.client.logout()
        urls = [reverse("marketplace:index"), reverse("marketplace:create"), reverse("marketplace:mine"), reverse("messaging:marketplace"), thread.get_absolute_url()] + [self.url(action) for action in ["detail", "edit", "delete", "sold", "contact"]]
        for url in urls:
            for method in [self.client.get, self.client.post]:
                with self.subTest(url=url, method=method):
                    self.assertRedirects(method(url), f"/?next={url}", fetch_redirect_response=False)

    def test_csrf_required_for_mutations(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.buyer)
        thread = self.create_thread()
        for url in [reverse("marketplace:create"), self.url("edit"), self.url("delete"), self.url("sold"), self.url("contact"), thread.get_absolute_url()]:
            with self.subTest(url=url):
                self.assertEqual(client.post(url, self.data).status_code, 403)
        client.force_login(self.seller)
        page = client.get(reverse("marketplace:create"))
        self.assertContains(page, "csrfmiddlewaretoken")
        token = client.cookies["csrftoken"].value
        self.assertEqual(client.post(reverse("marketplace:create"), {**self.data, "csrfmiddlewaretoken": token}).status_code, 302)

    def test_contact_specific_listing_is_deduplicated_without_connections(self):
        self.client.force_login(self.buyer)
        response = self.client.post(self.url("contact"))
        thread = MarketplaceConversation.objects.get()
        self.assertRedirects(response, thread.get_absolute_url())
        self.client.post(self.url("contact"))
        self.assertEqual(MarketplaceConversation.objects.count(), 1)
        self.assertEqual(thread.buyer, self.buyer)
        self.assertEqual(thread.seller, self.seller)
        self.assertEqual(thread.listing, self.listing)
        another = Listing.objects.create(seller=self.seller, **{**self.data, "title": "Desk"})
        self.client.post(self.url("contact", another))
        self.assertEqual(MarketplaceConversation.objects.count(), 2)

    def test_database_enforces_conversation_uniqueness(self):
        thread = self.create_thread()
        with self.assertRaises(IntegrityError), transaction.atomic():
            MarketplaceConversation.objects.create(listing=self.listing, buyer=self.buyer, seller=self.seller, listing_title=thread.title, listing_price=thread.price)

    def test_seller_cannot_contact_self_or_create_conversation_with_get(self):
        self.assertEqual(self.client.post(self.url("contact")).status_code, 403)
        self.client.force_login(self.buyer)
        self.assertEqual(self.client.get(self.url("contact")).status_code, 405)
        self.assertFalse(MarketplaceConversation.objects.exists())

    def test_participants_can_send_messages_and_outsiders_cannot(self):
        thread = self.create_thread()
        for user in [self.buyer, self.seller]:
            self.client.force_login(user)
            response = self.client.post(thread.get_absolute_url(), {"body": "  Is it available?  ", "sender": self.outsider.pk})
            self.assertRedirects(response, thread.get_absolute_url())
            self.assertEqual(MarketplaceMessage.objects.latest("pk").sender, user)
            self.assertEqual(MarketplaceMessage.objects.latest("pk").body, "Is it available?")
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(thread.get_absolute_url()).status_code, 404)
        self.assertEqual(self.client.post(thread.get_absolute_url(), {"body": "intrusion"}).status_code, 404)
        self.assertEqual(MarketplaceMessage.objects.count(), 2)
        with self.assertRaises(PermissionDenied):
            messaging.send_message(conversation=thread, sender=self.outsider, body="no")

    def test_empty_and_overlong_messages_rejected_and_html_escaped(self):
        thread = self.create_thread()
        self.client.force_login(self.buyer)
        for body in ["   ", "x" * 5001]:
            response = self.client.post(thread.get_absolute_url(), {"body": body})
            self.assertContains(response, "role=\"alert\"")
            self.assertEqual(MarketplaceMessage.objects.count(), 0)
        self.client.post(thread.get_absolute_url(), {"body": "<script>bad()</script>"})
        self.assertContains(self.client.get(thread.get_absolute_url()), "&lt;script&gt;bad()&lt;/script&gt;")

    def test_marketplace_inbox_only_lists_participant_threads(self):
        thread = self.create_thread()
        self.client.force_login(self.buyer)
        self.assertContains(self.client.get(reverse("messaging:marketplace")), thread.get_absolute_url())
        self.assertContains(self.client.get(reverse("messaging:inbox")), thread.get_absolute_url())
        self.client.force_login(self.outsider)
        self.assertNotContains(self.client.get(reverse("messaging:marketplace")), thread.get_absolute_url())

    def test_sold_listing_retains_thread_and_blocks_new_buyers(self):
        thread = self.create_thread()
        messaging.send_message(conversation=thread, sender=self.buyer, body="Hello")
        self.client.post(self.url("sold"))
        self.client.force_login(self.buyer)
        self.assertRedirects(self.client.post(self.url("contact")), thread.get_absolute_url())
        self.assertContains(self.client.get(thread.get_absolute_url()), "Sold")
        self.assertContains(self.client.get(thread.get_absolute_url()), "Hello")
        self.assertEqual(self.client.post(thread.get_absolute_url(), {"body": "Thanks"}).status_code, 302)
        self.client.force_login(self.outsider)
        self.client.post(self.url("contact"))
        self.assertEqual(MarketplaceConversation.objects.count(), 1)

    def test_deleted_listing_retains_conversation_context_and_messages(self):
        thread = self.create_thread()
        messaging.send_message(conversation=thread, sender=self.buyer, body="Pickup tonight")
        self.client.post(self.url("delete"))
        thread.refresh_from_db()
        self.assertIsNone(thread.listing)
        self.assertEqual(thread.title, "Mini fridge")
        self.client.force_login(self.buyer)
        response = self.client.get(thread.get_absolute_url())
        self.assertContains(response, "Listing removed")
        self.assertContains(response, "Pickup tonight")
        self.assertContains(response, "$40.00")
        self.assertEqual(self.client.post(thread.get_absolute_url(), {"body": "Thank you"}).status_code, 302)

    def test_home_preview_uses_real_available_listing(self):
        response = self.client.get(reverse("home"))
        self.assertContains(response, self.listing.get_absolute_url())
        self.client.post(self.url("sold"))
        self.assertNotContains(self.client.get(reverse("home")), self.listing.get_absolute_url())

    def test_removed_uploads_are_cleaned_after_successful_commit(self):
        self.client.post(self.url("edit"), {**self.data, "photo": photo_upload()})
        self.listing.refresh_from_db()
        original_path = Path(self.listing.photo.path)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(self.url("edit"), {**self.data, "photo-clear": "on"})
        self.assertFalse(original_path.exists())
        self.client.post(self.url("edit"), {**self.data, "photo": photo_upload()})
        self.listing.refresh_from_db()
        replacement_path = Path(self.listing.photo.path)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(self.url("delete"))
        self.assertFalse(replacement_path.exists())

    def test_edit_does_not_revert_concurrent_sale(self):
        original_save = ListingForm.save

        def mark_sold_before_save(form, *args, **kwargs):
            Listing.objects.filter(pk=form.instance.pk).update(status="sold")
            return original_save(form, *args, **kwargs)

        with patch.object(ListingForm, "save", mark_sold_before_save):
            response = self.client.post(self.url("edit"), {**self.data, "title": "Edited during sale"})
        self.assertEqual(response.status_code, 302)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, "sold")
        self.assertEqual(self.listing.title, "Edited during sale")
