from django.contrib import admin

from .models import Catch, Cosmetic, OwnedCosmetic, Player, Spawn


@admin.register(Spawn)
class SpawnAdmin(admin.ModelAdmin):
    list_display = ("id", "rarity", "points", "chunk_row", "chunk_col", "appears_at", "expires_at")
    list_filter = ("rarity",)


@admin.register(Catch)
class CatchAdmin(admin.ModelAdmin):
    # Sort by accuracy to spot suspiciously perfect GPS.
    list_display = ("user", "spawn", "points", "caught_at", "accuracy_m")
    list_filter = ("spawn__rarity",)
    search_fields = ("user__email", "user__first_name", "user__last_name")


@admin.register(Player)
class PlayerAdmin(admin.ModelAdmin):
    list_display = ("user", "points", "lifetime_points", "last_seen_at", "last_catch_at")
    search_fields = ("user__email", "user__first_name", "user__last_name")


@admin.register(Cosmetic)
class CosmeticAdmin(admin.ModelAdmin):
    list_display = ("name", "kind", "price", "glyph", "css_class", "is_active", "sort_order")
    list_filter = ("kind", "is_active")
    list_editable = ("price", "is_active", "sort_order")
    prepopulated_fields = {"slug": ("name",)}
