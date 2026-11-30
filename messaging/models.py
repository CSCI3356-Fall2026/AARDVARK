from django.conf import settings
from django.db import models
from django.urls import reverse


class Conversation(models.Model):
    # Canonical ordering makes a pair unique regardless of who starts the chat.
    first = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE, related_name="direct_first")
    second = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE, related_name="direct_second")
    kind = models.CharField(max_length=12, default="direct", choices=[("direct","Direct"),("marketplace","Marketplace"),("clubs","Clubs"),("groups","Groups")])
    name = models.CharField(max_length=150, blank=True)
    club = models.OneToOneField("clubs.Club", null=True, blank=True, on_delete=models.CASCADE)
    community = models.OneToOneField("communities.Community", null=True, blank=True, on_delete=models.CASCADE)
    marketplace = models.OneToOneField("marketplace.MarketplaceConversation", null=True, blank=True, on_delete=models.CASCADE)
    first_read_id = models.PositiveBigIntegerField(default=0)
    second_read_id = models.PositiveBigIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-updated_at", "-pk"]
        constraints = [
            models.UniqueConstraint(fields=["first", "second"], name="direct_unique_pair"),
            models.CheckConstraint(condition=(models.Q(kind="direct", first__isnull=False, second__isnull=False, first__lt=models.F("second")) | (~models.Q(kind="direct") & models.Q(first__isnull=True, second__isnull=True))), name="direct_ordered_pair"),
        ]

    def get_absolute_url(self):
        return reverse("messaging:conversation", args=[self.pk])


class Message(models.Model):
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    deleted = models.BooleanField(default=False)
    hidden_for = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name="hidden_chat_messages", blank=True)
    marketplace_message = models.OneToOneField("marketplace.MarketplaceMessage", null=True, blank=True, on_delete=models.SET_NULL)
    body = models.TextField(max_length=5000)
    client_id = models.UUIDField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["pk"]
        indexes = [models.Index(fields=["conversation", "id"], name="direct_history_idx")]
        constraints = [models.UniqueConstraint(fields=["conversation", "sender", "client_id"], name="direct_unique_submission")]


class Membership(models.Model):
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    admin = models.BooleanField(default=False)
    read_id = models.PositiveBigIntegerField(default=0)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["conversation","user"], name="chat_unique_member")]


class Reaction(models.Model):
    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name="reactions")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    emoji = models.CharField(max_length=8)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["message","user"], name="chat_unique_reaction")]
