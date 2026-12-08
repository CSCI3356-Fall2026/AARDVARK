from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from accounts.test_onboarding import student
from lostfound.models import FoundItem, Claim, ClaimMessage
from .models import Notification
from .services import inbox


class FoundAlertTests(TestCase):
    def setUp(self):
        self.finder, self.claimant, self.other = [student(n) for n in ('Finder', 'Claimant', 'Other')]
        self.item = FoundItem.objects.create(title='Keys', category='keys', finder=self.finder, location='Gasson', found_on=timezone.localdate())
        self.claim = Claim.objects.create(item=self.item, claimant=self.claimant, lost_location='Gasson', lost_on=timezone.localdate(), details='Blue keyring')

    def test_new_claim_message_and_read_state_share_notifications(self):
        self.assertTrue(Notification.objects.filter(recipient=self.finder, claim=self.claim, key__startswith='claim-created:').exists())
        ClaimMessage.objects.create(claim=self.claim, sender=self.finder, body='Meet at the library')
        notices = inbox(self.claimant)
        self.assertEqual(notices[0]['url'], self.claim.get_absolute_url())
        self.assertIn('Meet at the library', notices[0]['text'])
        self.client.force_login(self.claimant)
        self.client.get(self.claim.get_absolute_url())
        self.assertFalse(Notification.objects.filter(recipient=self.claimant, claim=self.claim, read=False).exists())

    def test_approval_and_other_claim_closure_notify_owners(self):
        other_claim = Claim.objects.create(item=self.item, claimant=self.other, lost_location='Gasson', lost_on=timezone.localdate(), details='Other keys')
        self.client.force_login(self.finder)
        self.client.post(reverse('lostfound:approve', args=[self.claim.pk]))
        self.assertTrue(any('approved' in n['text'] for n in inbox(self.claimant)))
        self.assertTrue(any('closed' in n['text'] for n in inbox(self.other)))
        other_claim.refresh_from_db(); self.assertEqual(other_claim.status, 'closed')

    def test_decline_withdraw_and_private_access(self):
        self.client.force_login(self.finder)
        self.client.post(reverse('lostfound:decline', args=[self.claim.pk]))
        self.assertTrue(any('declined' in n['text'] for n in inbox(self.claimant)))
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(self.claim.get_absolute_url()).status_code, 404)
        self.assertEqual(inbox(self.other), [])
        second = FoundItem.objects.create(title='Bottle', category='bottles', finder=self.finder, location='Gasson', found_on=timezone.localdate())
        claim = Claim.objects.create(item=second, claimant=self.claimant, lost_location='Gasson', lost_on=timezone.localdate(), details='Bottle')
        self.client.force_login(self.claimant)
        self.client.post(reverse('lostfound:withdraw', args=[claim.pk]))
        self.assertTrue(any('withdrawn' in n['text'] for n in inbox(self.finder)))
