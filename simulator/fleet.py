"""Bus fleet state: each bus tracks its position along its route as a single
cumulative distance value, which is interpolated against the route's
polyline to produce smooth, continuous GPS traces."""

import random
from dataclasses import dataclass

from .geo import bearing_deg, haversine_km
from .routes import build_routes

SENSOR_OK = "ok"
SENSOR_DEGRADED = "degraded"
SENSOR_FAILED = "failed"

# Baseline operational noise — NOT an injected anomaly, just normal fleet
# variability (a sensor glitch that clears on its own).
BASELINE_DEGRADED_PROB = 0.02

MPH_TO_KMH = 1.60934


@dataclass
class RoutePath:
    route_id: str
    waypoints: list

    def __post_init__(self):
        cum = [0.0]
        for i in range(1, len(self.waypoints)):
            lat1, lon1 = self.waypoints[i - 1]
            lat2, lon2 = self.waypoints[i]
            cum.append(cum[-1] + haversine_km(lat1, lon1, lat2, lon2))
        self.cum_dist_km = cum
        self.total_km = cum[-1]

    def position_at(self, dist_km):
        """Interpolates (lat, lon, heading_deg) at a distance along the closed loop."""
        dist_km = dist_km % self.total_km
        for i in range(1, len(self.cum_dist_km)):
            if dist_km <= self.cum_dist_km[i]:
                seg_start = self.cum_dist_km[i - 1]
                seg_end = self.cum_dist_km[i]
                lat1, lon1 = self.waypoints[i - 1]
                lat2, lon2 = self.waypoints[i]
                seg_len = seg_end - seg_start
                frac = 0.0 if seg_len == 0 else (dist_km - seg_start) / seg_len
                lat = lat1 + (lat2 - lat1) * frac
                lon = lon1 + (lon2 - lon1) * frac
                heading = bearing_deg(lat1, lon1, lat2, lon2)
                return lat, lon, heading
        lat, lon = self.waypoints[-1]
        return lat, lon, 0.0


@dataclass
class Bus:
    bus_id: str
    route: RoutePath
    dist_km: float
    base_speed_mph: float
    odometer_km: float = 0.0
    sensor_status: str = SENSOR_OK

    def step(self, interval_sec, rng, now):
        """Advances the bus by interval_sec of travel and returns a clean event dict."""
        speed_mph = max(0.0, rng.gauss(self.base_speed_mph, 4.0))
        speed_mph = min(speed_mph, 45.0)
        distance_km = speed_mph * MPH_TO_KMH * (interval_sec / 3600.0)

        self.dist_km += distance_km
        self.odometer_km += distance_km
        lat, lon, heading = self.route.position_at(self.dist_km)
        self.sensor_status = SENSOR_DEGRADED if rng.random() < BASELINE_DEGRADED_PROB else SENSOR_OK

        return {
            "bus_id": self.bus_id,
            "route_id": self.route.route_id,
            "latitude": round(lat, 6),
            "longitude": round(lon, 6),
            "speed_mph": round(speed_mph, 1),
            "heading": round(heading, 1),
            "timestamp": now.isoformat(),
            "sensor_status": self.sensor_status,
            "odometer_km": round(self.odometer_km, 2),
        }


def build_fleet(num_buses=50, num_routes=10, seed=None):
    rng = random.Random(seed)
    routes_raw = build_routes(num_routes)
    routes = {route_id: RoutePath(route_id, waypoints) for route_id, waypoints in routes_raw.items()}
    route_ids = list(routes.keys())

    buses = []
    for i in range(num_buses):
        route = routes[route_ids[i % len(route_ids)]]
        bus = Bus(
            bus_id=f"BUS{i + 1:03d}",
            route=route,
            dist_km=rng.uniform(0, route.total_km),
            base_speed_mph=rng.uniform(12, 26),
        )
        buses.append(bus)
    return buses, routes
