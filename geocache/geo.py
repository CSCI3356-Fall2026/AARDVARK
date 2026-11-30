import math

from . import config 

EARTH_RADIUS_M = 6_371_000
METERS_PER_DEGREE_LAT = 111_320

# Chunk size in degrees. Longitude degrees shrink with latitude; over a few miles that's constant
CHUNK_DLAT = config.CHUNK_SIZE_M / METERS_PER_DEGREE_LAT
CHUNK_DLNG = config.CHUNK_SIZE_M / (METERS_PER_DEGREE_LAT * math.cos(math.radians(config.ORIGIN_LAT)))


def distance_m(lat1, lng1, lat2, lng2):
    # circle distance in meters (haversine)
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))


def chunk_of(lat, lng):
    #The (row, col) of the chunk containing a point
    return (math.floor((lat - config.ORIGIN_LAT) / CHUNK_DLAT),
            math.floor((lng - config.ORIGIN_LNG) / CHUNK_DLNG))


def chunk_bounds(row, col):
    #(south, west, north, east) of a chunk 
    south = config.ORIGIN_LAT + row * CHUNK_DLAT
    west = config.ORIGIN_LNG + col * CHUNK_DLNG
    return south, west, south + CHUNK_DLAT, west + CHUNK_DLNG


def chunk_center(row, col):
    south, west, north, east = chunk_bounds(row, col)
    return (south + north) / 2, (west + east) / 2


def point_in_chunk(row, col, u, v, inset=config.CHUNK_EDGE_INSET):
    #Map u, v in [0, 1) to a point inside the chunk, keeping `inset` away from its edges 
    south, west, _, _ = chunk_bounds(row, col)
    scale = 1 - 2 * inset
    return south + (inset + u * scale) * CHUNK_DLAT, west + (inset + v * scale) * CHUNK_DLNG


def chunks_within(lat, lng, radius_m):
    #Every chunk that might overlap a circle (a bounding-box superset) 
    dlat = radius_m / METERS_PER_DEGREE_LAT
    dlng = radius_m / (METERS_PER_DEGREE_LAT * math.cos(math.radians(lat)))
    row_lo, col_lo = chunk_of(lat - dlat, lng - dlng)
    row_hi, col_hi = chunk_of(lat + dlat, lng + dlng)
    return [(r, c) for r in range(row_lo, row_hi + 1) for c in range(col_lo, col_hi + 1)]


def in_play_area(lat, lng):
    return any(distance_m(lat, lng, a.lat, a.lng) <= a.campus_radius_m + config.PLAY_RADIUS_M
               for a in config.ANCHORS)


def on_campus(lat, lng):
    return any(distance_m(lat, lng, a.lat, a.lng) <= a.campus_radius_m for a in config.ANCHORS)


def play_area_circles():
    #For drawing the boundary on the map
    return [{"name": a.name, "lat": a.lat, "lng": a.lng,
             "campus_radius": a.campus_radius_m,
             "play_radius": a.campus_radius_m + config.PLAY_RADIUS_M} for a in config.ANCHORS]
    
