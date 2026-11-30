"""Every tunable number for the Campus Hunt game lives here.

Distances are in meters, times in seconds.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Anchor:
    """A BC campus. Its own radius counts as "on campus"; play extends PLAY_RADIUS_M past that."""
    name: str
    lat: float
    lng: float
    campus_radius_m: float


# Approximate campus centers. Check these against a map before launch.
ANCHORS = (
    Anchor("Chestnut Hill (Main Campus)", 42.3360, -71.1690, 550),
    Anchor("Brighton Campus", 42.3432, -71.1596, 250),
    Anchor("Newton Campus", 42.3434, -71.1928, 250),
)

# "Within 1 mile of campus."
PLAY_RADIUS_M = 1609

# The world is cut into square chunks this size. Each chunk rolls for a spawn every epoch.
CHUNK_SIZE_M = 150
# Chunk (0, 0) starts here. Changing it reshuffles every chunk, so leave it alone once live.
ORIGIN_LAT = ANCHORS[0].lat
ORIGIN_LNG = ANCHORS[0].lng

# A new spawn roll happens in each chunk every EPOCH_S.
EPOCH_S = 20 * 60
# Chance that a chunk gets a code in a given epoch.
ON_CAMPUS_SPAWN_CHANCE = 0.45
OFF_CAMPUS_SPAWN_CHANCE = 0.20
# A spawn appears at a random moment within its epoch (spread out so the map never goes quiet)...
SPAWN_DELAY_MAX_S = EPOCH_S
# ...and stays up for this long (the countdown timer the player sees).
MIN_LIFETIME_S = 6 * 60
MAX_LIFETIME_S = 15 * 60
# Spawns are kept this far from chunk edges so neighbors don't stack on the boundary.
CHUNK_EDGE_INSET = 0.1

# (rarity, weight, points)
RARITIES = (
    ("common", 70, 10),
    ("rare", 25, 25),
    ("legendary", 5, 100),
)

# The map shows codes within this distance of the player.
VIEW_RADIUS_M = 450
# You must be this close to catch a code...
CATCH_RADIUS_M = 35
# ...plus up to this much slack for GPS error.
ACCURACY_ALLOWANCE_M = 15
# GPS readings worse than this are rejected outright.
MAX_ACCURACY_M = 60
# Moving faster than this between check-ins is treated as spoofed location (~70 mph).
MAX_SPEED_MPS = 31
# Minimum gap between two catches.
CATCH_COOLDOWN_S = 10

# How many badges a player can show on their profile at once.
MAX_SHOWCASED_BADGES = 3
LEADERBOARD_SIZE = 20


# Spawn lookup only checks the current and previous epoch, so a spawn can never outlive that window.
assert SPAWN_DELAY_MAX_S + MAX_LIFETIME_S <= 2 * EPOCH_S

