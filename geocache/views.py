import json

from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from frontend.views import _page

from . import config, geo, services
from .models import Cosmetic, OwnedCosmetic
from .services import GameError

SECTION = "hunt"


def _error_json(error):
    return JsonResponse({"ok": False, "error": error.code, "message": error.message, **error.extra},
                        status=error.status)


@require_GET
def play(request):
    player = services.player_for(request.user)
    game = {
        "center": {"lat": config.ANCHORS[0].lat, "lng": config.ANCHORS[0].lng},
        "areas": geo.play_area_circles(),
        "catchRadius": config.CATCH_RADIUS_M,
        "accuracyAllowance": config.ACCURACY_ALLOWANCE_M,
        "maxAccuracy": config.MAX_ACCURACY_M,
        "viewRadius": config.VIEW_RADIUS_M,
        "nearbyUrl": reverse("geocache:nearby"),
        "claimUrl": reverse("geocache:claim"),
    }
    return _page(request, "geocache/play.html", "Campus Hunt", SECTION, player=player, game=game)


@require_GET
def nearby(request):
    try:
        lat, lng, accuracy = services.parse_position(
            request.GET.get("lat"), request.GET.get("lng"), request.GET.get("accuracy"))
        player, spawns = services.nearby(request.user, lat, lng, accuracy)
    except GameError as error:
        return _error_json(error)
    return JsonResponse({
        "ok": True,
        "server_time": timezone.now().isoformat(),
        "in_play_area": geo.in_play_area(lat, lng),
        "points": player.points,
        "spawns": spawns,
    })


@require_POST
def claim(request):
    try:
        data = json.loads(request.body or b"{}")
    except ValueError:
        return _error_json(GameError("invalid_request", "Send a valid JSON object.", status=400))
    if not isinstance(data, dict):
        return _error_json(GameError("invalid_request", "Send a JSON object.", status=400))
    try:
        spawn_id = int(data.get("spawn_id"))
    except (TypeError, ValueError):
        return _error_json(GameError("not_found", "That code doesn't exist.", status=404))
    try:
        lat, lng, accuracy = services.parse_position(data.get("lat"), data.get("lng"), data.get("accuracy"))
        catch, player = services.claim(request.user, spawn_id, lat, lng, accuracy)
    except GameError as error:
        return _error_json(error)
    return JsonResponse({"ok": True, "awarded": catch.points, "rarity": catch.spawn.rarity,
                         "points": player.points})


@require_GET
def shop(request):
    player = services.player_for(request.user)
    owned = {o.cosmetic_id: o for o in OwnedCosmetic.objects.filter(user=request.user)}
    sections = []
    for kind, label in Cosmetic.Kind.choices:
        items = []
        for item in Cosmetic.objects.filter(kind=kind, is_active=True):
            mine = owned.get(item.id)
            equipped = bool(mine) and (
                mine.showcased if kind == Cosmetic.Kind.BADGE
                else item.id in (player.equipped_frame_id, player.equipped_banner_id))
            items.append({"item": item, "owned": bool(mine), "equipped": equipped,
                          "affordable": player.points >= item.price})
        sections.append({"kind": kind, "label": label + "s", "items": items})
    return _page(request, "geocache/shop.html", "Points Shop", SECTION, player=player, sections=sections,
                 max_badges=config.MAX_SHOWCASED_BADGES, flair=services.flair_for(request.user))


def _shop_action(request, action, success):
    try:
        cosmetic_id = int(request.POST.get("cosmetic_id"))
        action(request.user, cosmetic_id)
    except (TypeError, ValueError):
        messages.error(request, "Something went wrong. Try again.")
    except GameError as error:
        messages.error(request, error.message)
    else:
        if success:
            messages.success(request, success)
    return redirect("geocache:shop")


@require_POST
def buy(request):
    return _shop_action(request, services.buy, "Bought! It's on your profile now.")


@require_POST
def equip(request):
    return _shop_action(request, services.equip, "Equipped.")


@require_POST
def unequip(request):
    return _shop_action(request, services.unequip, "Taken off.")


@require_GET
def leaderboard(request):
    period = "week" if request.GET.get("period") == "week" else "all"
    rows = services.leaderboard(period)
    for row in rows:
        row["flair"] = services.flair_for(row["user"])
        row["is_me"] = row["user"].id == request.user.id
        profile = getattr(row["user"], "profile", None)
        row["photo_url"] = profile.photo.url if profile and profile.photo else ""
    return _page(request, "geocache/leaderboard.html", "Leaderboard", SECTION, rows=rows, period=period,
                 me=services.player_for(request.user))
