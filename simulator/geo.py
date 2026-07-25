"""Lightweight geo helpers for city-scale (< ~20km) route generation.

Uses a flat-earth (equirectangular) approximation for projecting a
destination point, which is accurate enough at this scale, plus haversine
for measuring distances along a route.
"""

import math

EARTH_RADIUS_KM = 6371.0088
KM_PER_DEGREE_LAT = 111.32


def haversine_km(lat1, lon1, lat2, lon2):
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def destination_point(lat, lon, bearing_deg, distance_km):
    bearing_rad = math.radians(bearing_deg)
    delta_lat = (distance_km / KM_PER_DEGREE_LAT) * math.cos(bearing_rad)
    delta_lon = (distance_km / (KM_PER_DEGREE_LAT * math.cos(math.radians(lat)))) * math.sin(bearing_rad)
    return lat + delta_lat, lon + delta_lon


def bearing_deg(lat1, lon1, lat2, lon2):
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dlambda = math.radians(lon2 - lon1)
    x = math.sin(dlambda) * math.cos(phi2)
    y = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(dlambda)
    theta = math.atan2(x, y)
    return (math.degrees(theta) + 360) % 360
