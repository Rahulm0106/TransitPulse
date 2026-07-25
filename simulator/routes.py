"""Generates closed-loop bus routes radiating out from a Chicago-based origin.

Each route is an outbound leg away from downtown followed by an inbound leg
back, on a slightly different bearing so it reads as a loop rather than a
there-and-back line, with a gentle sinusoidal "wiggle" so the polyline looks
more like real streets than a straight ray. Every route starts and ends at
exactly the same point so a bus looping the route sees no discontinuity at
the wrap-around.
"""

import math

from .geo import destination_point

CHICAGO_CENTER = (41.8781, -87.6298)  # lat, lon
NUM_ROUTES = 10
ROUTE_LEG_DISTANCE_KM = 6.0
POINTS_PER_LEG = 20


def _leg_waypoints(origin, bearing_deg, distance_km, n_points, wiggle_deg=6.0):
    lat0, lon0 = origin
    pts = []
    for i in range(1, n_points + 1):
        frac = i / n_points
        dist = distance_km * frac
        wiggle = wiggle_deg * math.sin(frac * math.pi * 2)
        pts.append(destination_point(lat0, lon0, bearing_deg + wiggle, dist))
    return pts


def build_routes(num_routes=NUM_ROUTES):
    """Returns {route_id: [(lat, lon), ...]} — a closed-loop polyline per route."""
    routes = {}
    for r in range(num_routes):
        route_id = f"R{r + 1:02d}"
        out_bearing = (360 / num_routes) * r
        back_bearing = (out_bearing + 180 + 12) % 360

        outbound = _leg_waypoints(CHICAGO_CENTER, out_bearing, ROUTE_LEG_DISTANCE_KM, POINTS_PER_LEG)
        far_point = outbound[-1]
        inbound = _leg_waypoints(far_point, back_bearing, ROUTE_LEG_DISTANCE_KM, POINTS_PER_LEG - 1)

        waypoints = [CHICAGO_CENTER] + outbound + inbound + [CHICAGO_CENTER]
        routes[route_id] = waypoints
    return routes
