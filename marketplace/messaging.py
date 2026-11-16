"""Marketplace messaging boundary for the future shared messaging app.

No connection lookup: a buyer may contact the seller about a specific listing.
Only this module creates threads or messages. A teammate can replace these
operations with their shared conversation API without changing listing views.
"""
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone

from .models import Listing, MarketplaceConversation, MarketplaceMessage


def conversations_for(user):
    return MarketplaceConversation.objects.filter(Q(buyer=user) | Q(seller=user)).select_related("listing", "buyer", "seller")


def unread_count(user):
    """Conversations with a message from the other participant since this user last opened them."""
    from_other = MarketplaceMessage.objects.filter(conversation=OuterRef("pk")).exclude(sender=user)
    count = 0
    for role in ("buyer", "seller"):
        mine = MarketplaceConversation.objects.filter(**{role: user})
        count += mine.filter(**{f"{role}_read_at__isnull": True}).filter(Exists(from_other)).count()
        count += mine.filter(Exists(from_other.filter(created_at__gt=OuterRef(f"{role}_read_at")))).count()
    return count


def mark_read(*, conversation, user):
    role = "buyer" if user.pk == conversation.buyer_id else "seller"
    MarketplaceConversation.objects.filter(pk=conversation.pk).update(**{f"{role}_read_at": timezone.now()})


@transaction.atomic
def contact_listing(*, listing_id, buyer):
    if not buyer.is_authenticated:
        raise PermissionDenied
    listing = get_object_or_404(Listing.objects.select_for_update(), pk=listing_id)
    if listing.seller_id == buyer.pk:
        raise PermissionDenied("You cannot contact yourself about your listing.")
    existing = MarketplaceConversation.objects.filter(listing=listing, buyer=buyer).first()
    if existing:
        return existing  # Existing threads remain usable after a sale.
    if listing.status != Listing.Status.AVAILABLE:
        raise ValidationError("This listing has been sold. New inquiries are closed.")
    conversation, _ = MarketplaceConversation.objects.get_or_create(
        listing=listing, buyer=buyer,
        defaults={"seller": listing.seller, "listing_title": listing.title, "listing_price": listing.price},
    )
    return conversation


@transaction.atomic
def send_message(*, conversation, sender, body):
    if not sender.is_authenticated or sender.pk not in (conversation.buyer_id, conversation.seller_id):
        raise PermissionDenied
    body = body.strip()
    if not body or len(body) > 5000:
        raise ValidationError("Enter a message of 1–5000 characters.")
    message = MarketplaceMessage.objects.create(conversation=conversation, sender=sender, body=body)
    MarketplaceConversation.objects.filter(pk=conversation.pk).update(updated_at=timezone.now())
    return message
