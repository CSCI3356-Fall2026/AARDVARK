from marketplace import messaging
from .views import DOCK_APPS


def dock_apps(request):
    """Every page gets the dock, including ones rendered outside frontend's _page helper."""
    unread = messaging.unread_count(request.user) if request.user.is_authenticated else 0
    return {"dock_apps": DOCK_APPS, "unread_messages": unread}
