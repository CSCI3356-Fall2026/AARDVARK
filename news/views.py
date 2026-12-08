from urllib.parse import urlencode

from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.views.decorators.http import require_GET

from frontend.views import _page
from .models import Article, Topic, age_label
from .refresh import is_refreshing, last_refreshed, refresh_if_stale, refresh_failed
from .sources import SOURCES, SOURCES_BY_KEY

PER_PAGE = 18


def search_articles(query):
    """Stories whose headline, summary or outlet mention the query."""
    return Article.objects.filter(
        Q(title__icontains=query) | Q(summary__icontains=query) | Q(publisher__icontains=query))


@require_GET
def index(request):
    refresh_if_stale()
    query = request.GET.get("q", "").strip()[:100]
    topic = request.GET.get("topic", "")
    topic = topic if topic in Topic.values else ""
    source = request.GET.get("source", "")
    source = source if source in SOURCES_BY_KEY else ""

    articles = search_articles(query) if query else Article.objects.all()
    if topic:
        articles = articles.filter(topic=topic)
    # Count before narrowing to one source, so the other source chips stay visible and say
    # how many stories each would show for the current search and topic.
    counts = dict(articles.values_list("source").annotate(n=Count("id")))
    if source:
        articles = articles.filter(source=source)
    page = Paginator(articles, PER_PAGE).get_page(request.GET.get("page"))

    def link(**changes):
        params = {"q": query, "topic": topic, "source": source, **changes}
        params = {key: value for key, value in params.items() if value}
        return "?" + urlencode(params) if params else "?"

    topic_tabs = [{"label": "All", "url": link(topic=""), "active": not topic}] + [
        {"label": label, "url": link(topic=value), "active": topic == value} for value, label in Topic.choices]
    source_chips = [{"label": "All sources", "url": link(source=""), "active": not source}] + [
        {"label": s["name"], "url": link(source=s["key"]), "active": source == s["key"], "count": counts.get(s["key"], 0)}
        for s in SOURCES if counts.get(s["key"]) or source == s["key"]]

    return _page(
        request, "news/index.html", "News", "news",
        articles=page, page=page, query=query, topic=topic, source=SOURCES_BY_KEY.get(source),
        topic_tabs=topic_tabs, source_chips=source_chips, sources=SOURCES,
        previous_url=link(page=page.previous_page_number()) if page.has_previous() else "",
        next_url=link(page=page.next_page_number()) if page.has_next() else "",
        filtered=bool(query or topic or source), has_any=Article.objects.exists(),
        refreshing=is_refreshing(), refresh_failed=refresh_failed(), last_checked=age_label(last_refreshed()) if last_refreshed() else "",
    )
