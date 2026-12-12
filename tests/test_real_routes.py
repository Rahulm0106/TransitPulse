"""Putting simulated buses on real CTA routes."""

import numpy as np
from shapely.geometry import LineString

from export.real_routes import longest_path, remap, select_routes, street_name
from simulator.routes import build_routes


def test_street_names_are_readable():
    assert street_name("79TH") == "79th"
    assert street_name("KIMBALL/HOMAN") == "Kimball/Homan"
    assert street_name("COTTAGE GROVE") == "Cottage Grove"


def test_select_routes_takes_busiest_operating_routes_that_have_geometry():
    rid = {"routes": [
        {"route_id": "1", "status": "operating", "weekday_2019": 100},
        {"route_id": "2", "status": "operating", "weekday_2019": 300},
        {"route_id": "3", "status": "retired_before_2019", "weekday_2019": 900},
        {"route_id": "4", "status": "operating", "weekday_2019": 200},
        {"route_id": "5", "status": "operating", "weekday_2019": 999},  # no geometry
    ]}
    assert select_routes(rid, {"1", "2", "3", "4"}, n=2) == ["2", "4"]


def test_longest_path_picks_the_longest_merged_piece():
    geom = {"type": "MultiLineString", "coordinates": [[[0, 0], [0, 1]], [[0, 1], [0, 2]], [[5, 5], [5, 5.1]]]}
    assert longest_path(geom).length > 1.9


def test_remap_keeps_progress_around_the_loop():
    sim = LineString([(lon, lat) for lat, lon in build_routes()["R01"]])
    real = LineString([(-87.70, 41.80), (-87.60, 41.80)])  # a straight east-west route
    coords = list(sim.coords)
    far = coords[len(coords) // 2]  # about halfway round the loop = the far end
    lons, lats = remap(sim, real, [coords[0][0], far[0]], [coords[0][1], far[1]])
    assert abs(lons[0] - -87.70) < 0.01  # start of the loop -> start of the route
    assert abs(lons[1] - -87.60) < 0.02  # far point -> far end of the route
    assert np.allclose(lats, 41.80)  # always on the real line
