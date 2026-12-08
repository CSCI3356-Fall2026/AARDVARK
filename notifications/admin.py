from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html

from .models import ContentReport


@admin.register(ContentReport)
class ContentReportAdmin(admin.ModelAdmin):
    list_display = ("title", "kind", "reason", "created_at", "reviewed")
    list_filter = ("reviewed", "kind", "reason")
    readonly_fields = ("reporter", "kind", "post_id", "title", "original_post", "reason", "details", "created_at")

    @admin.display(description="Original post")
    def original_post(self, report):
        routes = {"listing": "marketplace:detail", "found": "lostfound:detail", "event": "events:detail"}
        return format_html('<a href="{}">Open post</a>', reverse(routes[report.kind], args=[report.post_id]))

    def has_add_permission(self, request):
        return False
