from django.contrib import admin
from .models import Club, ClubRole, ClubMembership
# Register your models here.
class ClubRoleInline(admin.TabularInline):
    model = ClubRole
    extra = 1

class ClubMembershipInline(admin.TabularInline):
    model = ClubMembership
    extra = 1
    autocomplete_fields = ["user"]

@admin.register(Club)
class ClubAdmin(admin.ModelAdmin):
    list_display = ["name", "manager", "founded_year"]
    search_fields = ["name"]
    prepopulated_fields = {"slug": ("name",)}
    autocomplete_fields = ["manager"]
    inlines = [ClubRoleInline, ClubMembershipInline]

@admin.register(ClubMembership)
class ClubMembershipAdmin(admin.ModelAdmin):
    list_display = ["user", "club", "role", "joined_at"]
    list_filter = ["club"]
    search_fields = ["user__email", "user__first_name", "user__last_name"]



