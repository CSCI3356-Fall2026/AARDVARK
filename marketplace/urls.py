from django.urls import path
from . import views
from messaging.views import market_redirect

app_name = "marketplace"
urlpatterns = [
    path("", views.index, name="index"),
    path("new/", views.create, name="create"),
    path("mine/", views.mine, name="mine"),
    path("<int:pk>/", views.detail, name="detail"),
    path("<int:pk>/edit/", views.edit, name="edit"),
    path("<int:pk>/delete/", views.delete, name="delete"),
    path("<int:pk>/sold/", views.mark_sold, name="sold"),
    path("<int:pk>/contact/", views.contact, name="contact"),
    path("conversations/<int:pk>/", market_redirect, name="conversation"),
]
