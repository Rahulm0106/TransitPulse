"""Ridership ingestion: validation rules, quarantine reasons, de-duplication, paging."""

from datetime import date, timedelta

import pytest

from ingestion import ridership
from ingestion.ridership import dedupe, split_records, validate


def rec(**over):
    base = {"route": "9", "date": "2024-05-14T00:00:00.000", "daytype": "W", "rides": "17000"}
    base.update(over)
    return base


def test_valid_record_is_cleaned_and_typed():
    ok, reason = validate(rec())
    assert reason is None
    assert ok == {"route": "9", "ride_date": date(2024, 5, 14), "daytype": "W", "rides": 17000}


@pytest.mark.parametrize("bad,reason", [
    ({"route": None}, "missing_route"),
    ({"route": "  "}, "missing_route"),
    ({"date": "not-a-date"}, "invalid_date"),
    ({"date": None}, "invalid_date"),
    ({"daytype": "X"}, "invalid_daytype"),
    ({"rides": "abc"}, "invalid_rides"),
    ({"rides": None}, "invalid_rides"),
    ({"rides": "-5"}, "negative_rides"),
])
def test_invalid_records_get_a_specific_reason(bad, reason):
    ok, why = validate(rec(**bad))
    assert ok is None and why == reason


def test_future_dates_are_rejected():
    tomorrow = (date.today() + timedelta(days=1)).isoformat() + "T00:00:00.000"
    assert validate(rec(date=tomorrow))[1] == "future_date"


def test_zero_rides_is_valid_because_routes_can_be_suspended():
    assert validate(rec(rides="0"))[1] is None


def test_split_records_separates_clean_and_quarantined():
    clean, quarantined = split_records([rec(), rec(rides="-1"), rec(route="4")])
    assert len(clean) == 2 and len(quarantined) == 1
    assert quarantined[0]["reason_code"] == "negative_rides"


def test_dedupe_keeps_last_record_for_each_route_and_day():
    a, _ = validate(rec(rides="100"))
    b, _ = validate(rec(rides="200"))
    c, _ = validate(rec(route="4"))
    unique, dropped = dedupe([a, b, c])
    assert dropped == 1
    assert {r["route"]: r["rides"] for r in unique} == {"9": 200, "4": 17000}


class FakeResponse:
    def __init__(self, rows):
        self.rows = rows

    def raise_for_status(self):
        pass

    def json(self):
        return self.rows


class FakeSession:
    def __init__(self, rows):
        self.rows, self.calls = rows, []

    def get(self, url, params, timeout):
        self.calls.append(params["$offset"])
        return FakeResponse(self.rows[params["$offset"]: params["$offset"] + params["$limit"]])


def test_pagination_walks_every_page_and_stops():
    rows = [rec(route=str(i)) for i in range(25)]
    session = FakeSession(rows)
    pages = list(ridership.fetch_pages(page_size=10, session=session))
    assert [len(p) for p in pages] == [10, 10, 5]
    assert session.calls == [0, 10, 20]
