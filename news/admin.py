from django.contrib import admin

from .models import Article


@admin.register(Article)
class ArticleAdmin(admin.ModelAdmin):
    list_display = ["title", "publisher", "topic", "published_at"]
    list_filter = ["source", "topic"]
    search_fields = ["title", "summary", "publisher"]
    date_hierarchy = "published_at"
