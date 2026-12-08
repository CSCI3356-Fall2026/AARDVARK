from django.contrib import admin
from .models import Community, CommunityMembership

# Register your models here.

class CommunityMembershipInline(admin.TabularInline):
    model = CommunityMembership
    extra = 1
    autocomplete_fields = ["user"]


@admin.register(Community)
class CommunityAdmin(admin.ModelAdmin):
    list_display = ["name", "manager", "created_at"]
    search_fields = ["name"]
    autocomplete_fields = ["manager"]
    readonly_fields = ["slug"]
    inlines = [CommunityMembershipInline]

    def save_model(self, request, obj, form, change):
        if not change and not obj.manager_id:
            obj.manager = request.user
        super().save_model(request, obj, form, change)

    def save_related(self, request, form, formsets, change):
        """After memberships are saved, make sure the manager is a member."""
        super().save_related(request, form, formsets, change)
        community = form.instance
        if community.manager_id:
            CommunityMembership.objects.get_or_create(community=community, user_id=community.manager_id)


@admin.register(CommunityMembership)
class CommunityMembershipAdmin(admin.ModelAdmin):
    list_display = ["user", "community", "joined_at"]
    list_filter = ["community"]
    search_fields = ["user__email", "user__first_name", "user__last_name", "community__name"]