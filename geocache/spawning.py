# Where and when QR codes spawn

# Each chunk gets one roll per epoch. The roll is seeded from a server secret plus
#(row, col, epoch), so every player sees the same spawns, nothing has to run on a
# schedule, and nobody can predict spawns without the secret. A spawn is written to
# the database the first time it is shown to someone, so catches can point at it. 


import hashlib
import hmac
import random
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone as dt_timezone

from django.conf import settings
from django.db import IntegrityError

from . import config, geo
from .models import Spawn


@dataclass(frozen=True)
class PlannedSpawn:
    row: int
    col: int
    epoch: int
    lat: float
    lng: float
    rarity: str
    points: int
    appears_at: datetime
    expires_at: datetime
    code: str

    def is_active(self, now):
        return self.appears_at <= now < self.expires_at


def _secret():
    secret = getattr(settings, "GEOCACHE_SECRET", "") or settings.SECRET_KEY
    return secret.encode()


def _rng(row, col, epoch):
    digest = hmac.new(_secret(), f"spawn:{row}:{col}:{epoch}".encode(), hashlib.sha256).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def epoch_of(moment):
    return int(moment.timestamp() // config.EPOCH_S)


def epoch_start(epoch):
    return datetime.fromtimestamp(epoch * config.EPOCH_S, tz=dt_timezone.utc)


def _pick_rarity(rng):
    roll = rng.uniform(0, sum(weight for _, weight, _ in config.RARITIES))
    for name, weight, points in config.RARITIES:
        roll -= weight
        if roll < 0:
            return name, points
    name, _, points = config.RARITIES[-1]
    return name, points


def plan(row, col, epoch):
    # The spawn for this chunk and epoch, or None if the chunk rolled nothing

    # Always draws from the RNG in the same order so the result never change
    
    center = geo.chunk_center(row, col)
    if not geo.in_play_area(*center):
        return None
    rng = _rng(row, col, epoch)
    chance = config.ON_CAMPUS_SPAWN_CHANCE if geo.on_campus(*center) else config.OFF_CAMPUS_SPAWN_CHANCE
    spawns = rng.random() < chance
    lat, lng = geo.point_in_chunk(row, col, rng.random(), rng.random())
    rarity, points = _pick_rarity(rng)
    delay = rng.uniform(0, config.SPAWN_DELAY_MAX_S)
    lifetime = rng.randint(config.MIN_LIFETIME_S, config.MAX_LIFETIME_S)
    code = f"{rng.getrandbits(64):016x}"
    if not spawns or not geo.in_play_area(lat, lng):
        return None
    appears_at = epoch_start(epoch) + timedelta(seconds=delay)
    return PlannedSpawn(row, col, epoch, lat, lng, rarity, points,
                        appears_at, appears_at + timedelta(seconds=lifetime), code)


def materialize(planned):
    # Save a planned spawn (or fetch it if someone else already did)
    lookup = {"chunk_row": planned.row, "chunk_col": planned.col, "epoch": planned.epoch}
    defaults = {"lat": planned.lat, "lng": planned.lng, "rarity": planned.rarity, "points": planned.points,
                "appears_at": planned.appears_at, "expires_at": planned.expires_at, "code": planned.code}
    try:
        spawn, _ = Spawn.objects.get_or_create(**lookup, defaults=defaults)
    except IntegrityError:  # Two players hit the same new spawn at once.
        spawn = Spawn.objects.get(**lookup)
    return spawn


def active_near(lat, lng, now, radius_m=config.VIEW_RADIUS_M):
    
    # Spawns live right now within radius_m of a point, nearest first
    
    current = epoch_of(now)
    found = []
    for row, col in geo.chunks_within(lat, lng, radius_m):
        
        # A spawn from the previous epoch can still be running
        
        for epoch in (current - 1, current):
            planned = plan(row, col, epoch)
            if planned is None or not planned.is_active(now):
                continue
            distance = geo.distance_m(lat, lng, planned.lat, planned.lng)
            if distance <= radius_m:
                found.append((distance, planned))
    found.sort(key=lambda pair: pair[0])
    return [(distance, materialize(planned)) for distance, planned in found]


def purge_expired(before):
    
    # Delete spawns that expired before `before` and that nobody caught. Safe to run any time
    
    return Spawn.objects.filter(expires_at__lt=before, catches__isnull=True).delete()
