from accounts.test_utils import complete_student
from datetime import timedelta
from io import BytesIO
from tempfile import TemporaryDirectory

from PIL import Image
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import Major, Profile

from .models import Claim, ClaimMessage, FoundItem
from .views import MAX_PENDING_CLAIMS


def photo_upload(name="airpods.png"):
    output = BytesIO()
    Image.new("RGB", (20, 20), "white").save(output, "PNG")
    return SimpleUploadedFile(name, output.getvalue(), content_type="image/png")


class LostFoundTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.finder = User.objects.create_user("finder", "finder@bc.edu", first_name="Fiona", last_name="Finder")
        cls.owner = User.objects.create_user("owner", "owner@bc.edu", first_name="Owen", last_name="Owner")
        cls.other = User.objects.create_user("other", "other@bc.edu", first_name="Ollie")
        major = Major.objects.create(name="Computer Science")
        for user in (cls.finder, cls.owner, cls.other):
            Profile.objects.create(user=user, class_year=2027).majors.add(major)
            complete_student(user)

    def setUp(self):
        self.media = TemporaryDirectory()
        self.addCleanup(self.media.cleanup)
        media = override_settings(MEDIA_ROOT=self.media.name)
        media.enable()
        self.addCleanup(media.disable)
        self.today = timezone.localdate()
        self.item = self.make_item()

    def make_item(self, **fields):
        defaults = {"title": "White AirPods Pro case", "category": "electronics", "photo": photo_upload(),
                    "location": "O'Neill Library", "found_on": self.today - timedelta(days=1),
                    "question": "What's engraved on the case?", "finder": self.finder}
        return FoundItem.objects.create(**{**defaults, **fields})

    def make_claim(self, claimant=None, item=None, **fields):
        defaults = {"lost_location": "O'Neill, 3rd floor", "lost_on": self.today - timedelta(days=2),
                    "details": "Sticker of a dog on the back", "answer": "OJ"}
        return Claim.objects.create(item=item or self.item, claimant=claimant or self.owner, **{**defaults, **fields})

    def claim_data(self, **fields):
        return {"lost_location": "O'Neill, 3rd floor", "lost_on": (self.today - timedelta(days=2)).isoformat(),
                "details": "Sticker of a dog on the back", "answer": "OJ", **fields}

    def url(self, name, obj):
        return reverse(f"lostfound:{name}", args=[obj.pk])

    # ------------------------------------------------------------ posting

    def test_post_found_item_needs_photo_and_saves_finder(self):
        self.client.force_login(self.finder)
        data = {"title": "Blue Hydro Flask", "category": "bottles", "location": "Plex", "found_on": self.today.isoformat(),
                "description": "Has stickers", "finder": self.other.pk, "status": "returned"}
        response = self.client.post(reverse("lostfound:create"), data)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(FoundItem.objects.filter(title="Blue Hydro Flask").exists())

        response = self.client.post(reverse("lostfound:create"), {**data, "photo": photo_upload(), "at_bcpd": "on"})
        item = FoundItem.objects.get(title="Blue Hydro Flask")
        self.assertRedirects(response, item.get_absolute_url())
        self.assertEqual(item.finder, self.finder)  # Forged fields are ignored.
        self.assertEqual(item.status, FoundItem.Status.OPEN)
        self.assertTrue(item.at_bcpd)

    def test_found_date_cannot_be_in_the_future(self):
        self.client.force_login(self.finder)
        data = {"title": "Keys", "category": "keys", "location": "Gasson", "photo": photo_upload(),
                "found_on": (self.today + timedelta(days=1)).isoformat()}
        response = self.client.post(reverse("lostfound:create"), data)
        self.assertContains(response, "That date is in the future.")

    def test_only_finder_can_edit_or_delete(self):
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(self.url("edit", self.item)).status_code, 404)
        self.assertEqual(self.client.post(self.url("delete", self.item)).status_code, 404)
        self.client.force_login(self.finder)
        self.client.post(self.url("delete", self.item))
        self.assertFalse(FoundItem.objects.exists())

    def test_browse_filters_and_hides_returned_items(self):
        at_bcpd = self.make_item(title="Black wallet", category="bags", location="Stokes", at_bcpd=True)
        returned = self.make_item(title="Returned umbrella", category="other", status=FoundItem.Status.RETURNED)
        self.client.force_login(self.other)
        index = reverse("lostfound:index")
        page = self.client.get(index)
        self.assertContains(page, self.item.title)
        self.assertContains(page, at_bcpd.title)
        self.assertNotContains(page, returned.title)
        self.assertNotContains(self.client.get(index, {"where": "bcpd"}), self.item.title)
        self.assertNotContains(self.client.get(index, {"where": "finder"}), at_bcpd.title)
        self.assertNotContains(self.client.get(index, {"category": "bags"}), self.item.title)
        self.assertContains(self.client.get(index, {"q": "stokes"}), at_bcpd.title)

    def test_site_search_includes_found_items(self):
        self.client.force_login(self.other)
        self.assertContains(self.client.get(reverse("search"), {"q": "airpods"}), self.item.get_absolute_url())

    # ------------------------------------------------------------ claiming

    def test_claim_requires_answers_including_finders_question(self):
        self.client.force_login(self.owner)
        response = self.client.post(self.url("create_claim", self.item), self.claim_data(answer="", details=""))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Claim.objects.exists())

        response = self.client.post(self.url("create_claim", self.item), self.claim_data())
        claim = Claim.objects.get()
        self.assertRedirects(response, claim.get_absolute_url())
        self.assertEqual((claim.claimant, claim.status, claim.answer), (self.owner, Claim.Status.PENDING, "OJ"))

    def test_no_question_means_no_answer_field(self):
        item = self.make_item(question="")
        self.client.force_login(self.owner)
        self.assertNotContains(self.client.get(self.url("create_claim", item)), "The finder asks")
        self.client.post(self.url("create_claim", item), self.claim_data(answer=""))
        self.assertTrue(Claim.objects.filter(item=item).exists())

    def test_one_claim_per_person_per_item(self):
        claim = self.make_claim(status=Claim.Status.DECLINED)
        self.client.force_login(self.owner)
        response = self.client.post(self.url("create_claim", self.item), self.claim_data(details="Actually it has a crack"))
        self.assertRedirects(response, claim.get_absolute_url())
        self.assertEqual(Claim.objects.count(), 1)

    def test_finder_cannot_claim_own_item(self):
        self.client.force_login(self.finder)
        self.client.post(self.url("create_claim", self.item), self.claim_data())
        self.assertFalse(Claim.objects.exists())

    def test_items_at_bcpd_cannot_be_claimed_here(self):
        item = self.make_item(at_bcpd=True)
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(item.get_absolute_url()), "bring your BC ID")
        self.assertRedirects(self.client.post(self.url("create_claim", item), self.claim_data()), item.get_absolute_url())
        self.assertFalse(Claim.objects.exists())

    def test_limit_on_waiting_claims(self):
        for n in range(MAX_PENDING_CLAIMS):
            self.make_claim(claimant=self.other, item=self.make_item(title=f"AirPods {n}"))
        self.client.force_login(self.other)
        self.assertContains(self.client.get(self.item.get_absolute_url()), "claims waiting for an answer")
        self.client.post(self.url("create_claim", self.item), self.claim_data())
        self.assertFalse(Claim.objects.filter(item=self.item).exists())

    def test_future_lost_date_rejected(self):
        self.client.force_login(self.owner)
        response = self.client.post(self.url("create_claim", self.item), self.claim_data(lost_on=(self.today + timedelta(days=3)).isoformat()))
        self.assertContains(response, "That date is in the future.")

    # ------------------------------------------------------------ privacy and red flags

    def test_only_claimant_and_finder_see_a_claim(self):
        claim = self.make_claim()
        for user, status in ((self.owner, 200), (self.finder, 200), (self.other, 404)):
            self.client.force_login(user)
            self.assertEqual(self.client.get(claim.get_absolute_url()).status_code, status)

    def test_other_students_never_see_claim_answers(self):
        self.make_claim(details="Dog sticker", answer="OJ")
        self.client.force_login(self.other)
        page = self.client.get(self.item.get_absolute_url())
        self.assertNotContains(page, "Dog sticker")
        self.assertNotContains(page, "O&#x27;Neill, 3rd floor")

    def test_finder_sees_date_mismatch_and_declined_history(self):
        earlier = self.make_item(title="Earlier AirPods")
        self.make_claim(item=earlier, status=Claim.Status.DECLINED)
        claim = self.make_claim(lost_on=self.today)  # After the finder already had it.
        self.assertTrue(claim.lost_after_found)
        self.client.force_login(self.finder)
        detail = self.client.get(self.item.get_absolute_url())
        self.assertContains(detail, "Says they lost it after you found it")
        self.assertContains(detail, "1 earlier claim declined")
        self.assertContains(self.client.get(claim.get_absolute_url()), "1 other claim declined")

    # ------------------------------------------------------------ deciding and chatting

    def test_approving_returns_item_and_closes_other_claims(self):
        mine, theirs = self.make_claim(), self.make_claim(claimant=self.other)
        self.client.force_login(self.finder)
        self.client.post(self.url("approve", mine))
        mine.refresh_from_db(); theirs.refresh_from_db(); self.item.refresh_from_db()
        self.assertEqual((mine.status, theirs.status), (Claim.Status.APPROVED, Claim.Status.CLOSED))
        self.assertEqual(self.item.status, FoundItem.Status.RETURNED)
        self.assertIsNotNone(mine.decided_at)
        # The closed claim can't be approved afterwards.
        self.client.post(self.url("approve", theirs))
        theirs.refresh_from_db()
        self.assertEqual(theirs.status, Claim.Status.CLOSED)

    def test_only_finder_decides_and_only_claimant_withdraws(self):
        claim = self.make_claim()
        self.client.force_login(self.owner)
        self.assertEqual(self.client.post(self.url("approve", claim)).status_code, 404)
        self.client.post(self.url("decline", claim))
        claim.refresh_from_db()
        self.assertEqual(claim.status, Claim.Status.PENDING)

        self.client.force_login(self.finder)
        self.client.post(self.url("withdraw", claim))
        claim.refresh_from_db()
        self.assertEqual(claim.status, Claim.Status.PENDING)
        self.client.post(self.url("decline", claim))
        claim.refresh_from_db()
        self.assertEqual(claim.status, Claim.Status.DECLINED)

    def test_withdraw(self):
        claim = self.make_claim()
        self.client.force_login(self.owner)
        self.client.post(self.url("withdraw", claim))
        claim.refresh_from_db()
        self.assertEqual(claim.status, Claim.Status.WITHDRAWN)

    def test_chat_open_until_claim_closes(self):
        claim = self.make_claim()
        self.client.force_login(self.finder)
        self.client.post(claim.get_absolute_url(), {"body": "What's on the lock screen?"})
        self.client.force_login(self.owner)
        self.client.post(claim.get_absolute_url(), {"body": "My dog"})
        self.assertEqual(list(ClaimMessage.objects.values_list("sender", flat=True)), [self.finder.pk, self.owner.pk])

        Claim.objects.filter(pk=claim.pk).update(status=Claim.Status.DECLINED)
        self.client.post(claim.get_absolute_url(), {"body": "Please?"})
        self.assertEqual(ClaimMessage.objects.count(), 2)

    def test_finder_reads_every_claim_in_full_on_the_item_page(self):
        self.make_claim(details="Dog sticker on the back", answer="OJ")
        self.make_claim(claimant=self.other, details="It's white", answer="No idea")
        self.client.force_login(self.finder)
        page = self.client.get(self.item.get_absolute_url())
        self.assertContains(page, "Claims (2)")
        for text in ("Owen Owner", "Dog sticker on the back", "OJ", "Ollie", "It&#x27;s white", "No idea"):
            self.assertContains(page, text)
        self.assertContains(page, self.url("approve", Claim.objects.get(claimant=self.other)))

    def test_declining_goes_back_to_the_other_claims(self):
        claim = self.make_claim()
        self.client.force_login(self.finder)
        self.assertRedirects(self.client.post(self.url("decline", claim)), self.item.get_absolute_url())

    def test_mine_lists_posts_with_waiting_claims_and_my_claims(self):
        self.make_claim()
        self.client.force_login(self.finder)
        self.assertContains(self.client.get(reverse("lostfound:mine")), "1 claim · 1 to review")
        self.assertContains(self.client.get(reverse("lostfound:index")), "waiting for your answer")
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(reverse("lostfound:mine")), "Waiting for the finder")
