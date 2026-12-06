"""Lost & Found: students post things they found; owners claim them.

A claim is how someone says "that's mine". It asks for proof the finder can check
(where and when they lost it, a detail that isn't in the photo, the finder's own
question), and the private chat about the item lives on the claim, so nobody
can message a finder without first saying why the item is theirs.
"""
from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.db import models
from django.urls import reverse


def item_photo_path(instance, filename):
    return f"lostfound/{uuid4().hex}{Path(filename).suffix.lower()}"


def display_name(user):
    return user.get_full_name() or user.email or user.get_username()


class FoundItem(models.Model):
    class Category(models.TextChoices):
        ELECTRONICS = "electronics", "Electronics"
        CARDS = "cards", "IDs & cards"
        KEYS = "keys", "Keys"
        BAGS = "bags", "Bags & wallets"
        CLOTHING = "clothing", "Clothing"
        BOTTLES = "bottles", "Water bottles"
        JEWELRY = "jewelry", "Jewelry & accessories"
        BOOKS = "books", "Books & notes"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        OPEN = "open", "Unclaimed"
        RETURNED = "returned", "Returned"

    title = models.CharField(max_length=80)
    category = models.CharField(max_length=20, choices=Category.choices)
    description = models.TextField(max_length=1000, blank=True)
    photo = models.ImageField(upload_to=item_photo_path)
    location = models.CharField("where you found it", max_length=120)
    found_on = models.DateField("date found")
    at_bcpd = models.BooleanField("turned in to BCPD", default=False)
    # Shown to anyone claiming the item. The answer is never written down; the finder judges it.
    question = models.CharField("question for claimants", max_length=200, blank=True)
    finder = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="found_items")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-found_on", "-created_at", "-pk"]
        indexes = [models.Index(fields=["status", "-found_on"], name="lostfound_item_browse")]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("lostfound:detail", args=[self.pk])

    @property
    def finder_name(self):
        return display_name(self.finder)


class Claim(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Waiting for the finder"
        APPROVED = "approved", "Approved"
        DECLINED = "declined", "Declined"
        CLOSED = "closed", "Closed"  # The item went back to someone else.
        WITHDRAWN = "withdrawn", "Withdrawn"

    item = models.ForeignKey(FoundItem, on_delete=models.CASCADE, related_name="claims")
    claimant = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lostfound_claims")
    lost_location = models.CharField("where you think you lost it", max_length=120)
    lost_on = models.DateField("when you lost it")
    details = models.TextField("what makes it yours", max_length=1000)
    answer = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        # One try per person per item: after a "no" you can't keep guessing.
        constraints = [models.UniqueConstraint(fields=["item", "claimant"], name="lostfound_one_claim_per_item")]

    def __str__(self):
        return f"{self.claimant_name} → {self.item}"

    def get_absolute_url(self):
        return reverse("lostfound:claim", args=[self.pk])

    @property
    def claimant_name(self):
        return display_name(self.claimant)

    @property
    def can_chat(self):
        return self.status in (self.Status.PENDING, self.Status.APPROVED)

    @property
    def lost_after_found(self):
        """Says they lost it after the finder had already picked it up: a red flag for the finder."""
        return self.lost_on > self.item.found_on


class ClaimMessage(models.Model):
    claim = models.ForeignKey(Claim, on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    body = models.TextField(max_length=2000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "pk"]
