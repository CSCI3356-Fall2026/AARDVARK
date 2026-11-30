from django.contrib import admin

from .models import Claim, ClaimMessage, FoundItem


class ClaimInline(admin.TabularInline):
    model = Claim
    extra = 0
    fields = ["claimant", "status", "lost_location", "lost_on", "created_at"]
    readonly_fields = ["created_at"]


@admin.register(FoundItem)
class FoundItemAdmin(admin.ModelAdmin):
    list_display = ["title", "category", "location", "found_on", "at_bcpd", "status", "finder"]
    list_filter = ["status", "category", "at_bcpd"]
    search_fields = ["title", "description", "location"]
    inlines = [ClaimInline]


class ClaimMessageInline(admin.TabularInline):
    model = ClaimMessage
    extra = 0


@admin.register(Claim)
class ClaimAdmin(admin.ModelAdmin):
    # Lets staff spot someone making lots of claims that get declined.
    list_display = ["item", "claimant", "status", "lost_on", "created_at"]
    list_filter = ["status"]
    search_fields = ["claimant__email", "item__title"]
    inlines = [ClaimMessageInline]
