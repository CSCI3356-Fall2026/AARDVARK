from django.urls import path

from . import views

app_name = "connections"
urlpatterns = [
    path("", views.connections_page, name="index"),
    path("send/<int:user_id>/", views.send_request, name="send"),
    path("<int:pk>/accept/", views.accept_request, name="accept"),
    path("<int:pk>/decline/", views.decline_request, name="decline"),
    path("<int:pk>/cancel/", views.cancel_request, name="cancel"),
    path("<int:pk>/remove/", views.remove_connection, name="remove"),
    path("suggestions/<int:user_id>/dismiss/", views.dismiss_suggestion, name="dismiss"),
]
