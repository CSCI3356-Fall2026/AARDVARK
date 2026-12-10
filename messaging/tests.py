from accounts.test_utils import complete_student
from connections.models import Connection
from uuid import uuid4
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase, Client
from django.urls import reverse
from accounts.models import Profile, Major
from marketplace.models import Listing, MarketplaceConversation, MarketplaceMessage
from .models import Conversation, Message
from . import services


class MessagingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a = get_user_model().objects.create_user('alice', 'alice@bc.edu', first_name='Alice')
        cls.b = get_user_model().objects.create_user('bob', 'bob@bc.edu', first_name='Bob')
        cls.c = get_user_model().objects.create_user('carol', 'carol@bc.edu')
        major = Major.objects.create(name='Computer Science')
        for user in (cls.a, cls.b, cls.c):
            profile = Profile.objects.create(user=user, class_year=2027)
            profile.majors.add(major)
            complete_student(profile.user)

    def setUp(self):
        Connection.objects.get_or_create(from_user=self.a,to_user=self.b,defaults={"status":Connection.Accepted})
        Connection.objects.get_or_create(from_user=self.a,to_user=self.c,defaults={"status":Connection.Accepted})
        self.client.force_login(self.a)
        self.thread = services.start_conversation(self.a, self.b)

    def url(self, name):
        return reverse('messaging:'+name, args=[self.thread.pk])

    def send(self, body='Hello', token=None):
        return self.client.post(self.url('send'), {'body':body,'client_id':token or uuid4()}, HTTP_ACCEPT='application/json')

    def test_empty_marketplace_inquiry_hidden_from_seller_until_message(self):
        from marketplace.messaging import contact_listing
        from .unified import sync
        from .views import sidebar
        listing = Listing.objects.create(seller=self.a, title="Jersey", price=35, category="clothing")
        inquiry = contact_listing(listing_id=listing.pk, buyer=self.b)
        sync(self.a)
        chat = Conversation.objects.get(marketplace=inquiry)
        self.assertNotIn(chat.pk, [row["id"] for row in sidebar(self.a, "")])
        self.assertIn(chat.pk, [row["id"] for row in sidebar(self.b, "")])
        Message.objects.create(conversation=chat, sender=self.b, body="Is it available?", client_id=uuid4())
        self.assertIn(chat.pk, [row["id"] for row in sidebar(self.a, "")])
        self.assertTrue(MarketplaceConversation.objects.filter(pk=inquiry.pk).exists())

    def test_canonical_pair_and_no_self(self):
        self.assertEqual(services.start_conversation(self.b, self.a).pk, self.thread.pk)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Conversation.objects.create(first=self.a, second=self.b)
        self.assertEqual(self.client.post(reverse('messaging:start', args=[self.a.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse('messaging:start', args=[self.b.pk])).status_code, 405)
        self.assertRedirects(self.client.post(reverse('messaging:start', args=[self.b.pk])), self.thread.get_absolute_url())

    def test_send_history_sender_and_retry(self):
        token=uuid4()
        first=self.send('  Hi Bob  ', token)
        self.assertEqual(first.status_code,200)
        self.assertEqual(self.send('Hi Bob', token).json()['message']['id'], first.json()['message']['id'])
        self.assertEqual(Message.objects.count(),1)
        self.assertEqual(Message.objects.get().body,'Hi Bob')
        self.assertEqual(Message.objects.get().sender,self.a)
        response=self.client.get(self.url('history')).json()
        self.assertEqual(response['messages'][0]['body'],'Hi Bob')
        self.assertEqual(self.client.get(self.url('history'),{'after':Message.objects.get().pk}).json()['messages'],[])

    def test_invalid_input_and_cursors(self):
        for body in ('', ' \n ', 'x'*5001):
            self.assertEqual(self.send(body).status_code,400)
        self.assertEqual(self.send('hello','bad').status_code,400)
        for cursor in ('bad','-1','999999999999999999999999'):
            self.assertEqual(self.client.get(self.url('history'),{'after':cursor}).status_code,400)
        self.assertFalse(Message.objects.exists())

    def test_members_only_all_endpoints(self):
        message=self.send().json()['message']
        self.client.force_login(self.c)
        for name in ('conversation','history'):
            self.assertEqual(self.client.get(self.url(name)).status_code,404)
        self.assertEqual(self.send().status_code,404)
        self.assertEqual(self.client.post(self.url('read'),{'message_id':message['id']}).status_code,404)
        self.assertEqual(self.client.get(reverse('messaging:updates')).json()['conversations'],[])

    def test_auth_required(self):
        self.client.logout()
        for url in (reverse('messaging:inbox'),reverse('messaging:updates'),reverse('messaging:unread'),self.url('conversation'),self.url('history')):
            self.assertEqual(self.client.get(url).status_code,302)
        for url in (reverse('messaging:start',args=[self.b.pk]),self.url('send'),self.url('read')):
            self.assertEqual(self.client.post(url,{}).status_code,302)

    def test_csrf_required(self):
        client=Client(enforce_csrf_checks=True);client.force_login(self.a)
        for url in (reverse('messaging:start',args=[self.c.pk]),self.url('send'),self.url('read')):
            self.assertEqual(client.post(url,{'body':'hi','client_id':uuid4()}).status_code,403)
        for name in ('send','read'):
            self.assertEqual(self.client.get(self.url(name)).status_code,405)

    def test_unread_acknowledges_only_delivered_watermark(self):
        first=self.send('first').json()['message']['id']
        self.assertEqual(services.unread_count(self.b),1)
        self.assertEqual(services.unread_count(self.a),0)
        self.client.force_login(self.b)
        self.client.get(self.url('history'))
        self.assertEqual(services.unread_count(self.b),1)  # GET never marks read.
        self.client.force_login(self.a)
        second=self.send('second').json()['message']['id']
        self.client.force_login(self.b)
        self.client.post(self.url('read'),{'message_id':first})
        self.assertEqual(services.unread_count(self.b),1)
        self.client.post(self.url('read'),{'message_id':second})
        self.client.post(self.url('read'),{'message_id':first})
        self.assertEqual(services.unread_count(self.b),0)
        self.assertEqual(self.client.post(self.url('read'),{'message_id':99999}).status_code,404)

    def test_foreign_read_watermark_rejected(self):
        other=services.start_conversation(self.a,self.c)
        message=services.send_message(other,self.a,'Other thread',uuid4())
        self.assertEqual(self.client.post(self.url('read'),{'message_id':message.pk}).status_code,404)

    def test_ordering_and_previews(self):
        other=services.start_conversation(self.a,self.c)
        self.assertEqual(self.client.get(reverse('messaging:updates')).json()['conversations'][0]['id'],other.pk)
        self.send('Most recent')
        rows=self.client.get(reverse('messaging:updates')).json()['conversations']
        self.assertEqual(rows[0]['id'],self.thread.pk)
        self.assertEqual(rows[0]['preview'],'Most recent')

    def test_search_profiles_and_inactive_users(self):
        response=self.client.get(reverse('messaging:inbox'),{'q':'Bob'})
        self.assertContains(response,self.thread.get_absolute_url())
        self.assertContains(response,reverse('accounts:student',args=[self.b.pk]))
        self.assertContains(self.client.get(reverse('accounts:student',args=[self.b.pk])),reverse('messaging:start',args=[self.b.pk]))
        self.b.is_active=False;self.b.save()
        self.assertEqual(self.client.post(reverse('messaging:start',args=[self.b.pk])).status_code,404)

    def test_safe_rendering(self):
        payload='<img src=x onerror=alert(1)>'
        self.send(payload)
        response=self.client.get(self.thread.get_absolute_url())
        self.assertContains(response,'&lt;img src=x onerror=alert(1)&gt;')
        self.assertNotContains(response,payload)
        self.assertEqual(self.client.get(self.url('history')).json()['messages'][0]['body'],payload)

    def test_history_pagination(self):
        Message.objects.bulk_create([Message(conversation=self.thread,sender=self.a,body=str(i),client_id=uuid4()) for i in range(125)])
        page=self.client.get(self.thread.get_absolute_url())
        self.assertEqual(len(page.context['history']),50)
        newest=page.context['history'][0]['id']
        older=self.client.get(self.url('history'),{'before':newest}).json()
        self.assertEqual(len(older['messages']),50)
        self.assertTrue(older['has_older'])
        batch=self.client.get(self.url('history')).json()
        self.assertEqual(len(batch['messages']),100)
        self.assertTrue(batch['has_more'])

    def test_marketplace_preserved_and_badge_combined(self):
        listing=Listing.objects.create(title='Desk',description='Desk',price=10,category='furniture',seller=self.a)
        market=MarketplaceConversation.objects.create(listing=listing,buyer=self.b,seller=self.a,listing_title='Desk',listing_price=10)
        MarketplaceMessage.objects.create(conversation=market,sender=self.a,body='Pickup tomorrow')
        self.send('Private hello')
        self.client.force_login(self.b)
        self.assertEqual(self.client.get(reverse('messaging:unread')).json()['unread'],2)
        self.assertContains(self.client.get(reverse('messaging:inbox')),'2 unread')
        self.assertEqual(MarketplaceMessage.objects.get().body,'Pickup tomorrow')
        self.assertEqual(self.client.get(market.get_absolute_url()).status_code,200)
