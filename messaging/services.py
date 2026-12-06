from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q, Exists, OuterRef, Subquery
from django.db.models.functions import Greatest
from django.utils import timezone
from .models import Conversation, Message


def conversations_for(user):
    from .unified import accessible
    return accessible(user)


def other_user(conversation, user):
    return conversation.second if conversation.first_id == user.pk else conversation.first


def read_field(conversation, user):
    if user.pk not in (conversation.first_id, conversation.second_id):
        raise PermissionDenied
    return "first_read_id" if user.pk == conversation.first_id else "second_read_id"


def inbox_for(user):
    latest = Message.objects.filter(conversation=OuterRef("pk")).order_by("-pk")
    unread = Message.objects.filter(conversation=OuterRef("pk")).exclude(sender=user)
    return conversations_for(user).annotate(
        last_body=Subquery(latest.values("body")[:1]),
        last_time=Subquery(latest.values("created_at")[:1]),
        unread_first=Exists(unread.filter(pk__gt=OuterRef("first_read_id"))),
        unread_second=Exists(unread.filter(pk__gt=OuterRef("second_read_id"))),
    )


def unread_count(user):
    from .unified import accessible, watermark, visible
    return sum(visible(chat,user).exclude(sender=user).filter(pk__gt=watermark(chat,user)).exists() for chat in accessible(user))


def start_conversation(user, recipient):
    if not user.is_authenticated or user.pk == recipient.pk or not recipient.is_active:
        raise PermissionDenied
    from connections.permissions import connected
    if not connected(user, recipient):
        raise PermissionDenied("You must be connected with this student to send messages.")
    first, second = sorted([user.pk, recipient.pk])
    return Conversation.objects.get_or_create(first_id=first, second_id=second)[0]


@transaction.atomic
def send_message(conversation, user, body, client_id):
    from .unified import get_chat
    get_chat(user, conversation.pk)
    if conversation.kind == "direct":
        from connections.permissions import connected
        if not connected(user, other_user(conversation,user)):
            raise PermissionDenied("You must be connected with this student to send messages.")
    body = body.strip()
    if not body or len(body) > 5000:
        raise ValidationError("Enter a message of 1–5000 characters.")
    # Serialize sends in a thread so ordering, activity, and retries stay consistent.
    conversation = Conversation.objects.select_for_update().get(pk=conversation.pk)
    message, created = Message.objects.get_or_create(conversation=conversation, sender=user, client_id=client_id, defaults={"body": body})
    if created and conversation.marketplace_id:
        from marketplace.models import MarketplaceMessage, MarketplaceConversation
        old = MarketplaceMessage.objects.create(conversation=conversation.marketplace, sender=user, body=body)
        message.marketplace_message=old; message.save(update_fields=["marketplace_message"])
        MarketplaceConversation.objects.filter(pk=conversation.marketplace_id).update(updated_at=timezone.now())
    if created:
        Conversation.objects.filter(pk=conversation.pk).update(updated_at=timezone.now())
    return message


def mark_read(conversation, user, message_id):
    from notifications.services import read_conversation
    read_conversation(conversation,user,message_id)
    if conversation.kind != "direct":
        from .models import Membership
        member,_=Membership.objects.get_or_create(conversation=conversation,user=user)
        Membership.objects.filter(pk=member.pk).update(read_id=Greatest("read_id",message_id))
        if conversation.marketplace_id:
            from marketplace.messaging import mark_read as market_read
            market_read(conversation=conversation.marketplace,user=user)
        return
    field = read_field(conversation, user)
    Conversation.objects.filter(pk=conversation.pk).update(**{field: Greatest(field, message_id)})
