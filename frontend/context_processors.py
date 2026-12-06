from marketplace import messaging
from messaging.views import total_unread
from .views import DOCK_APPS


def dock_apps(request):
    """Every page gets the dock, including ones rendered outside frontend's _page helper."""
    unread = total_unread(request.user) if request.user.is_authenticated else 0
    return {"dock_apps": DOCK_APPS, "unread_messages": unread}
