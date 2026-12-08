from django.db.models.signals import post_save, post_delete
from django.dispatch import receiver
from connections.models import Connection
from events.models import RSVP
from messaging.models import Message
from marketplace.models import MarketplaceMessage
from .services import notify

@receiver(post_save,sender=Connection)
def connection_notice(sender,instance,created,**kwargs):
    if created and instance.status==Connection.Pending:
        notify(instance.to_user_id,instance.from_user_id,'connection',f'connection:{instance.pk}',connection=instance)

@receiver(post_save,sender=RSVP)
def rsvp_notice(sender,instance,created,**kwargs):
    if not created:return
    event=instance.event
    recipients={event.organizer_id}
    if event.club_id and event.club.manager_id:recipients.add(event.club.manager_id)
    if event.community_id and event.community.manager_id:recipients.add(event.community.manager_id)
    for recipient in recipients:notify(recipient,instance.student_id,'rsvp',f'rsvp:{event.pk}:{instance.student_id}',event=event)

@receiver(post_save,sender=Message)
def message_notice(sender,instance,created,**kwargs):
    if not created or instance.marketplace_message_id or instance.conversation.kind=='marketplace':return
    from messaging.unified import accessible
    from django.contrib.auth import get_user_model
    chat=instance.conversation
    if chat.kind=='direct':recipients={chat.first_id,chat.second_id}
    elif chat.club_id:recipients=set(chat.club.memberships.values_list('user_id',flat=True))|{chat.club.manager_id}
    elif chat.community_id:recipients=set(chat.community.memberships.values_list('user_id',flat=True))|{chat.community.manager_id}
    else:recipients=set(chat.memberships.values_list('user_id',flat=True))
    for recipient in recipients-{None,instance.sender_id}:
        notify(recipient,instance.sender_id,'message',f'chat:{chat.pk}',conversation=chat,message_id=instance.pk)

@receiver(post_save,sender=MarketplaceMessage)
def marketplace_notice(sender,instance,created,**kwargs):
    if created:
        chat=instance.conversation
        recipient=chat.seller_id if chat.buyer_id==instance.sender_id else chat.buyer_id
        notify(recipient,instance.sender_id,'message',f'market:{chat.pk}',marketplace=chat,message_id=instance.pk)


@receiver(post_delete, sender=RSVP)
def remove_canceled_rsvp_notice(sender, instance, **kwargs):
    from .models import Notification
    Notification.objects.filter(kind="rsvp", event_id=instance.event_id, actor_id=instance.student_id).delete()


from lostfound.models import Claim, ClaimMessage


@receiver(post_save, sender=Claim)
def found_claim_notice(sender, instance, created, **kwargs):
    if created:
        notify(instance.item.finder_id, instance.claimant_id, "lostfound", f"claim-created:{instance.pk}", claim=instance)


@receiver(post_save, sender=ClaimMessage)
def found_message_notice(sender, instance, created, **kwargs):
    if created:
        claim = instance.claim
        recipient = claim.item.finder_id if instance.sender_id == claim.claimant_id else claim.claimant_id
        notify(recipient, instance.sender_id, "lostfound", f"claim-message:{claim.pk}", claim=claim, message_id=instance.pk)
