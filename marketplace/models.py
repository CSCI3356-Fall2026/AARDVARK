"""Listings and the minimal listing-specific messaging integration.

General DMs, connections, and club conversations remain owned by the messaging
teammate. See marketplace.messaging for the boundary they can adopt later.
"""
from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.urls import reverse


def listing_photo_path(instance, filename):
    return f"marketplace/{uuid4().hex}{Path(filename).suffix.lower()}"


class Listing(models.Model):
    class Category(models.TextChoices):
        BOOKS = "books", "Books"
        ELECTRONICS = "electronics", "Electronics"
        FURNITURE = "furniture", "Furniture"
        CLOTHING = "clothing", "Clothing"
        DORM = "dorm", "Dorm essentials"
        SPORTS = "sports", "Sports & outdoors"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        AVAILABLE = "available", "Available"
        SOLD = "sold", "Sold"

    title = models.CharField(max_length=160)
    description = models.TextField(max_length=5000)
    price = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(0)])
    category = models.CharField(max_length=20, choices=Category.choices)
    photo = models.ImageField(upload_to=listing_photo_path, blank=True)
    seller = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="marketplace_listings")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.AVAILABLE)

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [models.Index(fields=["status", "-created_at"], name="market_listing_browse")]
        constraints = [
            models.CheckConstraint(condition=models.Q(price__gte=0), name="market_listing_price_nonnegative"),
            models.CheckConstraint(condition=models.Q(status__in=["available", "sold"]), name="market_listing_valid_status"),
        ]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("marketplace:detail", args=[self.pk])

    @property
    def seller_name(self):
        return self.seller.get_full_name() or self.seller.email or self.seller.get_username()


class MarketplaceConversation(models.Model):
    # SET_NULL preserves messages if a seller deletes a listing; snapshots retain context.
    listing = models.ForeignKey(Listing, null=True, blank=True, on_delete=models.SET_NULL, related_name="conversations")
    buyer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="marketplace_purchases")
    seller = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="marketplace_sales")
    listing_title = models.CharField(max_length=160)
    listing_price = models.DecimalField(max_digits=10, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    # When each participant last opened the thread; newer messages from the other side are unread.
    buyer_read_at = models.DateTimeField(null=True, blank=True)
    seller_read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-updated_at", "-pk"]
        constraints = [
            models.UniqueConstraint(fields=["listing", "buyer"], name="market_unique_listing_buyer"),
            models.CheckConstraint(condition=~models.Q(buyer=models.F("seller")), name="market_distinct_participants"),
        ]

    @property
    def title(self):
        return self.listing.title if self.listing_id else self.listing_title

    @property
    def price(self):
        return self.listing.price if self.listing_id else self.listing_price

    def get_absolute_url(self):
        return reverse("marketplace:conversation", args=[self.pk])


class MarketplaceMessage(models.Model):
    conversation = models.ForeignKey(MarketplaceConversation, on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    body = models.TextField(max_length=5000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "pk"]
