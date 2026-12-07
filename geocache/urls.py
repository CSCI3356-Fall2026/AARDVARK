from django.urls import path

from . import views

app_name = "geocache"

urlpatterns = [
    path("", views.play, name="play"),
    path("nearby/", views.nearby, name="nearby"),
    path("claim/", views.claim, name="claim"),
    path("shop/", views.shop, name="shop"),
    path("shop/buy/", views.buy, name="buy"),
    path("shop/equip/", views.equip, name="equip"),
    path("shop/unequip/", views.unequip, name="unequip"),
    path("leaderboard/", views.leaderboard, name="leaderboard"),
]
