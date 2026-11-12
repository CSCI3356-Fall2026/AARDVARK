from django.urls import path
from django.views.generic import RedirectView
from . import views

app_name = "events"
urlpatterns = [
    path("", views.index, name="index"),
    path("new/", views.create, name="create"),
    path("fall-concert/", RedirectView.as_view(pattern_name="events:index", permanent=False)),
    path("<int:pk>/", views.detail, name="detail"),
    path("<int:pk>/edit/", views.edit, name="edit"),
    path("<int:pk>/delete/", views.delete, name="delete"),
    path("<int:pk>/rsvp/", views.rsvp, name="rsvp"),
    path("<int:pk>/rsvp/cancel/", views.cancel_rsvp, name="cancel_rsvp"),
]
