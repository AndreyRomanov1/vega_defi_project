"""Целостность очищенных данных."""
import hashlib
import json

import pandas as pd
import pytest

from basisgate.config import COINS, DATA_END, DATA_START, PROCESSED_DIR


def test_files_match_manifest():
    manifest = json.loads((PROCESSED_DIR / "manifest.json").read_text())
    for name, digest in manifest["files"].items():
        assert hashlib.sha256((PROCESSED_DIR / name).read_bytes()).hexdigest() == digest, name


@pytest.mark.parametrize("coin", COINS)
def test_hourly_grid_is_complete(coin):
    df = pd.read_csv(PROCESSED_DIR / f"{coin}_1h.csv", index_col=0, parse_dates=True)
    expected = pd.date_range(DATA_START, DATA_END, freq="1h", inclusive="left", tz="UTC")
    assert df.index.equals(expected)
    assert not df.isna().any().any()
    assert (df["price"] > 0).all()
