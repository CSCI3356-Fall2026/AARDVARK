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
    list_display = ["name", "status", "manager", "applicant", "submitted_at"]
    list_filter = ["status", "category"]
    readonly_fields = ["submitted_at", "reviewed_at", "reviewed_by"]
    search_fields = ["name"]
    prepopulated_fields = {"slug": ("name",)}
    autocomplete_fields = ["manager"]
    inlines = [ClubRoleInline, ClubMembershipInline]

    def save_model(self, request, obj, form, change):
        if not change and not obj.manager_id:
            obj.manager = request.user
        super().save_model(request, obj, form, change)

    def save_related(self, request, form, formsets, change):
        """After roles and memberships are saved, make sure the manager is a member."""
        super().save_related(request, form, formsets, change)
        club = form.instance
        if club.manager_id:
            ClubMembership.objects.get_or_create(club=club, user_id=club.manager_id)

@admin.register(ClubMembership)
class ClubMembershipAdmin(admin.ModelAdmin):
    list_display = ["user", "club", "role", "joined_at"]
    list_filter = ["club"]
    search_fields = ["user__email", "user__first_name", "user__last_name"]



