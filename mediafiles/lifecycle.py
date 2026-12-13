"""Release image storage only after the last referencing row commits its change."""
from django.apps import apps
from django.db import transaction
from django.db.models import Q

IMAGE_FIELDS = {
    "accounts.Profile": ("photo",),
    "events.Event": ("photo", "original_photo"),
    "clubs.Club": ("logo", "banner"),
    "communities.Community": ("logo",),
    "marketplace.Listing": ("photo",),
    "lostfound.FoundItem": ("photo",),
}


def release_image(storage, name, using="default"):
    if not name:
        return

    def cleanup():
        for label, fields in IMAGE_FIELDS.items():
            query = Q()
            for field in fields:
                query |= Q(**{field: name})
            if apps.get_model(label).objects.using(using).filter(query).exists():
                return
        storage.delete(name)

    transaction.on_commit(cleanup, using=using)


def remember_images(sender, instance, using="default", raw=False, **kwargs):
    if raw or not instance.pk:
        return
    fields = IMAGE_FIELDS[sender._meta.label]
    previous = sender.objects.using(using).filter(pk=instance.pk).values(*fields).first()
    instance._previous_images = previous or {}


def release_replaced_images(sender, instance, using="default", raw=False, **kwargs):
    if raw:
        return
    for field, old_name in getattr(instance, "_previous_images", {}).items():
        if old_name and old_name != getattr(instance, field).name:
            release_image(sender._meta.get_field(field).storage, old_name, using)
    instance._previous_images = {}


def release_deleted_images(sender, instance, using="default", **kwargs):
    for field in IMAGE_FIELDS[sender._meta.label]:
        image = getattr(instance, field)
        release_image(image.storage, image.name, using)


def connect_image_cleanup():
    from django.db.models.signals import pre_save, post_save, post_delete
    for label in IMAGE_FIELDS:
        model = apps.get_model(label)
        for signal, receiver, suffix in (
            (pre_save, remember_images, "remember"),
            (post_save, release_replaced_images, "replace"),
            (post_delete, release_deleted_images, "delete"),
        ):
            signal.connect(receiver, sender=model, dispatch_uid=f"mediafiles.{label}.{suffix}")
