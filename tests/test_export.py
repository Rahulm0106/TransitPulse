"""Snapshot export helpers: valid JSON, atomic writes, no NaN."""

import json
import math

import pandas as pd

from export.export_snapshot import clean, records, write_json


def test_nan_and_nat_become_null_in_records():
    df = pd.DataFrame({"a": [1.0, math.nan], "t": [pd.Timestamp("2026-12-02"), pd.NaT]})
    out = records(df)
    assert out[1]["a"] is None and out[1]["t"] is None
    assert clean(df).iloc[0]["a"] == 1.0


def test_write_json_is_compact_valid_and_leaves_no_temp_file(tmp_path):
    size = write_json(str(tmp_path), "x.json", {"a": [1, 2], "when": pd.Timestamp("2026-12-02", tz="UTC")})
    assert size == (tmp_path / "x.json").stat().st_size
    assert json.loads((tmp_path / "x.json").read_text())["a"] == [1, 2]
    assert not list(tmp_path.glob("*.tmp"))


def test_write_json_rejects_nan_so_bad_data_never_ships(tmp_path):
    try:
        write_json(str(tmp_path), "bad.json", {"v": math.nan})
    except ValueError:
        pass
    else:
        raise AssertionError("NaN should be refused")
    assert not (tmp_path / "bad.json").exists()
    assert not list(tmp_path.glob("*.tmp"))
