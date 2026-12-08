from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver
from .models import Club, ClubMembership


@receiver(post_save, sender=Club)
def ensure_owner_membership(sender, instance, raw=False, using="default", **kwargs):
    if not raw and instance.manager_id:
        owner_id, group_id = instance.manager_id, instance.pk
        # Admin inlines save memberships in the same transaction; avoid duplicates.
        def ensure_current_owner():
            with transaction.atomic(using=using):
                group = Club.objects.using(using).select_for_update().filter(pk=group_id, manager_id=owner_id).first()
                if group is not None:
                    ClubMembership.objects.using(using).get_or_create(club=group, user_id=owner_id)
        transaction.on_commit(ensure_current_owner, using=using)
