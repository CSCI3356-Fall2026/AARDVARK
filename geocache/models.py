from django.conf import settings
from django.db import models


class Rarity(models.TextChoices):
    COMMON = "common", "Common"
    RARE = "rare", "Rare"
    LEGENDARY = "legendary", "Legendary"


class Spawn(models.Model):
    """A QR code floating somewhere on the map for a limited time.

    Spawns are planned deterministically (see spawning.py) and only saved the first time
    someone is near one, so there's no background job creating them.
    """
    chunk_row = models.IntegerField()
    chunk_col = models.IntegerField()
    epoch = models.BigIntegerField()
    lat = models.FloatField()
    lng = models.FloatField()
    rarity = models.CharField(max_length=12, choices=Rarity.choices)
    points = models.PositiveIntegerField()
    appears_at = models.DateTimeField()
    expires_at = models.DateTimeField(db_index=True)
    # Seeds the pattern drawn on the floating QR code.
    code = models.CharField(max_length=16)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["chunk_row", "chunk_col", "epoch"], name="one_spawn_per_chunk_epoch"),
        ]

    def is_active(self, now):
        return self.appears_at <= now < self.expires_at

    def __str__(self):
        return f"{self.get_rarity_display()} at chunk ({self.chunk_row}, {self.chunk_col}) epoch {self.epoch}"


class Catch(models.Model):
    """One player catching one spawn. Everyone can catch the same spawn once, like Pokémon GO."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="geocache_catches")
    spawn = models.ForeignKey(Spawn, on_delete=models.CASCADE, related_name="catches")
    points = models.PositiveIntegerField()
    caught_at = models.DateTimeField()
    # Where the player said they were, kept for reviewing suspicious catches.
    lat = models.FloatField()
    lng = models.FloatField()
    accuracy_m = models.FloatField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "spawn"], name="catch_each_spawn_once"),
        ]
        indexes = [models.Index(fields=["caught_at"])]

    def __str__(self):
        return f"{self.user} caught {self.spawn_id} for {self.points}"


class Cosmetic(models.Model):
    """Something points can buy for a profile."""

    class Kind(models.TextChoices):
        BADGE = "badge", "Badge"
        FRAME = "frame", "Photo frame"
        BANNER = "banner", "Banner"

    kind = models.CharField(max_length=10, choices=Kind.choices)
    slug = models.SlugField(unique=True)
    name = models.CharField(max_length=60)
    description = models.CharField(max_length=160, blank=True)
    price = models.PositiveIntegerField()
    # Badges show this emoji. Frames and banners use css_class, which must exist in cosmetics.css.
    glyph = models.CharField(max_length=8, blank=True)
    css_class = models.CharField(max_length=40, blank=True)
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["kind", "sort_order", "price"]

    def __str__(self):
        return f"{self.get_kind_display()}: {self.name}"


class Player(models.Model):
    """A student's game state: points, last known location, and equipped cosmetics."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="geocache_player")
    # Spendable balance.
    points = models.PositiveIntegerField(default=0)
    # Everything ever earned; spending doesn't lower it. Used for the all-time leaderboard.
    lifetime_points = models.PositiveIntegerField(default=0, db_index=True)
    last_lat = models.FloatField(null=True, blank=True)
    last_lng = models.FloatField(null=True, blank=True)
    last_accuracy_m = models.FloatField(null=True, blank=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    last_catch_at = models.DateTimeField(null=True, blank=True)
    equipped_frame = models.ForeignKey(Cosmetic, null=True, blank=True, on_delete=models.SET_NULL,
                                       related_name="+", limit_choices_to={"kind": Cosmetic.Kind.FRAME})
    equipped_banner = models.ForeignKey(Cosmetic, null=True, blank=True, on_delete=models.SET_NULL,
                                        related_name="+", limit_choices_to={"kind": Cosmetic.Kind.BANNER})

    def __str__(self):
        return f"{self.user} ({self.points} pts)"


class OwnedCosmetic(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="geocache_cosmetics")
    cosmetic = models.ForeignKey(Cosmetic, on_delete=models.CASCADE, related_name="owners")
    bought_at = models.DateTimeField(auto_now_add=True)
    # Badges only: shown on the profile (up to config.MAX_SHOWCASED_BADGES).
    showcased = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "cosmetic"], name="own_each_cosmetic_once"),
        ]

    def __str__(self):
        return f"{self.user} owns {self.cosmetic}"