# Game rules: catching codes, spending points, and the leaderboard.

# Views stay thin and call these. Every rule a cheater would want to skip is checked here,
# on the server; the browser only reports where the player is.

import math
from datetime import timedelta

from django.db import transaction
from django.contrib.auth import get_user_model
from django.db.models import Sum
from django.utils import timezone

from accounts.views import display_name

from . import config, geo, spawning
from .models import Catch, Cosmetic, OwnedCosmetic, Player, Spawn


class GameError(Exception):
    # A rule was broken. `code` is for the front end, `message` is for the player
    status = 400

    def __init__(self, code, message, status=None, **extra):
        super().__init__(message)
        self.code, self.message, self.extra = code, message, extra
        if status:
            self.status = status


def player_for(user):
    player, _ = Player.objects.get_or_create(user=user)
    return player


def _locked_player(user):
    player_for(user)
    return Player.objects.select_for_update().get(user=user)


def parse_position(lat, lng, accuracy):
    # Turn raw request values into floats, rejecting anything that isn't a real position
    try:
        lat, lng, accuracy = float(lat), float(lng), float(accuracy)
    except (TypeError, ValueError):
        raise GameError("bad_position", "We couldn't read your location.")
    if not all(math.isfinite(v) for v in (lat, lng, accuracy)) \
            or not (-90 <= lat <= 90 and -180 <= lng <= 180) or accuracy < 0:
        raise GameError("bad_position", "We couldn't read your location.")
    return lat, lng, accuracy


def _check_speed(player, lat, lng, accuracy, now):
    # Reject a jump between check-ins that no walker, biker or car could make

    # Both readings could be off by their accuracy, so that much of the jump doesn't count
    # (Readings rougher than MAX_ACCURACY_M are never stored, so the slack stays small)

    if player.last_seen_at is None or player.last_lat is None:
        return
    elapsed = max((now - player.last_seen_at).total_seconds(), 1)
    slack = min(accuracy, config.MAX_ACCURACY_M) + min(player.last_accuracy_m or 0, config.MAX_ACCURACY_M)
    jump = max(0, geo.distance_m(player.last_lat, player.last_lng, lat, lng) - slack)
    speed = jump / elapsed
    if speed > config.MAX_SPEED_MPS:
        raise GameError("too_fast", "Your location jumped too far, too fast. Give your GPS a moment and try again.",
                        status=403)


def check_in(user, lat, lng, accuracy, now=None):
    # Record where the player is (the map calls this as they move)
    now = now or timezone.now()
    with transaction.atomic():
        player = _locked_player(user)
        if accuracy > config.MAX_ACCURACY_M:
            # Too rough to trust (often a Wi-Fi guess before GPS locks on), so don't record it
            return player
        _check_speed(player, lat, lng, accuracy, now)
        player.last_lat, player.last_lng, player.last_accuracy_m, player.last_seen_at = lat, lng, accuracy, now
        player.save(update_fields=["last_lat", "last_lng", "last_accuracy_m", "last_seen_at"])
    return player


def nearby(user, lat, lng, accuracy, now=None):
    # Check in and list the live spawns around the player.#
    now = now or timezone.now()
    player = check_in(user, lat, lng, accuracy, now)
    if not geo.in_play_area(lat, lng):
        return player, []
    found = spawning.active_near(lat, lng, now)
    caught = set(Catch.objects.filter(user=user, spawn__in=[s for _, s in found]).values_list("spawn_id", flat=True))
    return player, [{
        "id": spawn.id,
        "lat": spawn.lat,
        "lng": spawn.lng,
        "rarity": spawn.rarity,
        "points": spawn.points,
        "code": spawn.code,
        "distance_m": round(distance),
        "expires_at": spawn.expires_at.isoformat(),
        "caught": spawn.id in caught,
    } for distance, spawn in found]


def claim(user, spawn_id, lat, lng, accuracy, now=None):
    # Catch a spawn. Raises GameError if any rule fails; returns the Catch otherwise
    now = now or timezone.now()
    with transaction.atomic():
        player = _locked_player(user)
        spawn = Spawn.objects.filter(pk=spawn_id).first()
        if spawn is None:
            raise GameError("not_found", "That code doesn't exist.", status=404)
        if not spawn.is_active(now):
            raise GameError("expired", "Too slow, that code already vanished.", status=410)
        if Catch.objects.filter(user=user, spawn=spawn).exists():
            raise GameError("already_caught", "You already caught this one.", status=409)
        if accuracy > config.MAX_ACCURACY_M:
            raise GameError("low_accuracy", f"Your GPS is only accurate to {round(accuracy)} m. "
                                            "Step outside or wait for a better signal.")
        distance = geo.distance_m(lat, lng, spawn.lat, spawn.lng)
        allowed = config.CATCH_RADIUS_M + min(accuracy, config.ACCURACY_ALLOWANCE_M)
        if distance > allowed:
            raise GameError("too_far", f"You're {round(distance)} m away. Get within {round(allowed)} m.",
                            status=403, distance_m=round(distance))
        _check_speed(player, lat, lng, accuracy, now)
        if player.last_catch_at and (now - player.last_catch_at).total_seconds() < config.CATCH_COOLDOWN_S:
            raise GameError("cooldown", "Catching too quickly. Wait a few seconds.", status=429)

        catch = Catch.objects.create(user=user, spawn=spawn, points=spawn.points, caught_at=now,
                                     lat=lat, lng=lng, accuracy_m=accuracy)
        player.points += spawn.points
        player.lifetime_points += spawn.points
        player.last_lat, player.last_lng, player.last_accuracy_m = lat, lng, accuracy
        player.last_seen_at = player.last_catch_at = now
        player.save()
    return catch, player


# Shop


def buy(user, cosmetic_id):
    with transaction.atomic():
        player = _locked_player(user)
        cosmetic = Cosmetic.objects.filter(pk=cosmetic_id, is_active=True).first()
        if cosmetic is None:
            raise GameError("not_found", "That item isn't for sale.", status=404)
        if OwnedCosmetic.objects.filter(user=user, cosmetic=cosmetic).exists():
            raise GameError("owned", f"You already own {cosmetic.name}.", status=409)
        if player.points < cosmetic.price:
            raise GameError("broke", f"{cosmetic.name} costs {cosmetic.price} points. "
                                     f"You have {player.points}.")
        player.points -= cosmetic.price
        player.save(update_fields=["points"])
        owned = OwnedCosmetic.objects.create(user=user, cosmetic=cosmetic)
        # New stuff goes straight on, as long as there's room
        _equip(player, owned, only_if_free=True)
    return owned


def _showcased_count(user):
    return OwnedCosmetic.objects.filter(user=user, showcased=True, cosmetic__kind=Cosmetic.Kind.BADGE).count()


def _equip(player, owned, only_if_free=False):
    kind = owned.cosmetic.kind
    if kind == Cosmetic.Kind.BADGE:
        if owned.showcased:
            return
        if _showcased_count(player.user) >= config.MAX_SHOWCASED_BADGES:
            if only_if_free:
                return
            raise GameError("badge_limit", f"You can show {config.MAX_SHOWCASED_BADGES} badges at once. "
                                           "Hide one first.")
        owned.showcased = True
        owned.save(update_fields=["showcased"])
        return
    field = "equipped_frame" if kind == Cosmetic.Kind.FRAME else "equipped_banner"
    if only_if_free and getattr(player, f"{field}_id"):
        return
    setattr(player, field, owned.cosmetic)
    player.save(update_fields=[field])


def equip(user, cosmetic_id):
    with transaction.atomic():
        player = _locked_player(user)
        owned = OwnedCosmetic.objects.select_related("cosmetic").filter(user=user, cosmetic_id=cosmetic_id).first()
        if owned is None:
            raise GameError("not_owned", "Buy it first.", status=403)
        _equip(player, owned)


def unequip(user, cosmetic_id):
    with transaction.atomic():
        player = _locked_player(user)
        owned = OwnedCosmetic.objects.select_related("cosmetic").filter(user=user, cosmetic_id=cosmetic_id).first()
        if owned is None:
            return
        if owned.cosmetic.kind == Cosmetic.Kind.BADGE:
            OwnedCosmetic.objects.filter(pk=owned.pk).update(showcased=False)
        elif player.equipped_frame_id == owned.cosmetic_id:
            player.equipped_frame = None
            player.save(update_fields=["equipped_frame"])
        elif player.equipped_banner_id == owned.cosmetic_id:
            player.equipped_banner = None
            player.save(update_fields=["equipped_banner"])


# Profile flair and leaderboard


def flair_for(user):
    # What a profile should show: frame and banner CSS classes plus showcased badges
    player = Player.objects.select_related("equipped_frame", "equipped_banner").filter(user=user).first()
    if player is None:
        return {"frame_class": "", "banner_class": "", "badges": [], "points": 0, "lifetime_points": 0}
    badges = (Cosmetic.objects.filter(owners__user=user, owners__showcased=True, kind=Cosmetic.Kind.BADGE)
              .order_by("-price"))
    return {
        "frame_class": player.equipped_frame.css_class if player.equipped_frame else "",
        "banner_class": player.equipped_banner.css_class if player.equipped_banner else "",
        "badges": list(badges),
        "points": player.points,
        "lifetime_points": player.lifetime_points,
    }


def leaderboard(period="all", now=None, limit=config.LEADERBOARD_SIZE):
    from accounts.discovery import completed_students
    eligible = completed_students().values("pk")
    # Ranked rows of {user, name, points}. `period` is "all" or "week"
    now = now or timezone.now()
    if period == "week":
        totals = (Catch.objects.filter(caught_at__gte=now - timedelta(days=7), user_id__in=eligible)
                  .values("user").annotate(total=Sum("points")).order_by("-total", "user")[:limit])
        pairs = [(row["user"], row["total"]) for row in totals]
    else:
        pairs = list(Player.objects.filter(lifetime_points__gt=0, user_id__in=eligible).order_by("-lifetime_points", "user")
                     .values_list("user", "lifetime_points")[:limit])
    users = get_user_model().objects.in_bulk([user_id for user_id, _ in pairs])
    rows, rank, previous = [], 0, None
    for position, (user_id, points) in enumerate(pairs, start=1):
        if points != previous:  # Ties share a rank.
            rank, previous = position, points
        user = users[user_id]
        rows.append({"rank": rank, "user": user, "name": display_name(user), "points": points})
    return rows
