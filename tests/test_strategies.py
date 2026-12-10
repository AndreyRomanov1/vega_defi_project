"""Инварианты стратегий: отсутствие подглядывания, сохранение капитала, издержки."""
import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import pytest

from basisgate.backtest import load_hourly, run
from basisgate.calibration import AlphaCalibration
from basisgate.config import ROOT
from basisgate.strategies import BUY_BASIS_SPREAD, SELL_BASIS_SPREAD, AsymmetricSpotEntity
from fractal.core.base import Action
from fractal.core.entities import UniswapV3SpotGlobalState

# короткое окно с переключениями гейта при параметрах по умолчанию
START = datetime(2025, 11, 15, tzinfo=timezone.utc)
END = datetime(2026, 2, 1, tzinfo=timezone.utc)
GATE = {"GATE_WINDOW_HOURS": 168, "GATE_EXIT": 0.0, "GATE_ENTER": 0.03, "GATE_MIN_HOLD_HOURS": 24}


@pytest.fixture(scope="module")
def cal():
    raw = json.loads((ROOT / "results" / "calibration.json").read_text())["BTC"]
    return AlphaCalibration(**{k: v for k, v in raw.items() if k in AlphaCalibration.__dataclass_fields__})


@pytest.fixture(scope="module")
def data():
    return load_hourly("BTC")


@pytest.fixture(scope="module")
def gated(cal, data):
    return run("gated", "BTC", cal, START, END, data=data, gate=GATE)


def switch_times(df: pd.DataFrame) -> pd.DatetimeIndex:
    in_basis = (df["SPOT_amount"] > 0).astype(int)
    return df.index[in_basis.diff().fillna(0) != 0]


def test_window_has_switches(gated):
    assert len(switch_times(gated[2])) >= 2


def test_gate_signal_uses_only_past_funding(cal, data, gated):
    """Решение на часе t не меняется, если подменить funding часа t и всех последующих."""
    t0 = switch_times(gated[2])[0]
    perturbed = data.copy()
    # +1%/ч: попади текущий час в окно, средний funding вырос бы на ~52% годовых
    perturbed.loc[perturbed.index >= t0, "funding_rate"] = 0.01
    _, _, df2 = run("gated", "BTC", cal, START, END, data=perturbed, gate=GATE)
    before = gated[2].index <= t0
    pd.testing.assert_series_equal(gated[2].loc[before, "SPOT_amount"] > 0, df2.loc[before, "SPOT_amount"] > 0)


def test_gate_signal_formula(cal, data, gated):
    """Сигнал в момент переключения совпадает со скользящим средним funding до часа t (не включая)."""
    strategy, _, df = gated
    t0 = switch_times(df)[0]
    _, to_basis, g = strategy.gate_log[0]
    alpha = 1 / (1 + cal.target_leverage)
    f_bar = data.loc[data.index < t0, "funding_rate"].iloc[-168:].mean() * 365 * 24
    r = (1 + data.loc[t0, "aave_rate"]) ** (365 * 24) - 1
    assert g == pytest.approx((1 - alpha) * f_bar - r, rel=1e-9)
    assert to_basis is False and g < GATE["GATE_EXIT"]


def test_switch_conserves_capital(gated, data):
    """На шаге переключения ΔNAV = −комиссии + funding + проценты Aave."""
    _, result, df = gated
    fees = pd.Series([r.fee_paid for r in result.execution_records],
                     index=[r.timestamp for r in result.execution_records]).groupby(level=0).sum()
    size = df["HEDGE_positions_0_amount"].fillna(0.0)
    for t in switch_times(df):
        i = df.index.get_loc(t)
        d_nav = df["net_balance"].iloc[i] - df["net_balance"].iloc[i - 1]
        funding = -size.iloc[i - 1] * df["price"].iloc[i] * df["funding_rate"].iloc[i]
        interest = df["AAVE_balance"].iloc[i - 1] * data.loc[t, "aave_rate"]
        price_pnl = (df["SPOT_amount"].iloc[i - 1] + size.iloc[i - 1]) * (df["price"].iloc[i] - df["price"].iloc[i - 1])
        assert d_nav == pytest.approx(-fees.get(t, 0.0) + funding + interest + price_pnl, abs=1e-3)


def test_hedge_is_delta_neutral_in_basis(gated):
    df = gated[2]
    in_basis = df["SPOT_amount"] > 0
    np.testing.assert_allclose(df.loc[in_basis, "HEDGE_positions_0_amount"], -df.loc[in_basis, "SPOT_amount"], rtol=1e-6)
    parked = ~in_basis
    assert (df.loc[parked, "HEDGE_balance"].abs() < 1e-6).all()


def test_asymmetric_spot_fees():
    spot = AsymmetricSpotEntity(buy_fee=BUY_BASIS_SPREAD, sell_fee=SELL_BASIS_SPREAD)
    spot.update_state(UniswapV3SpotGlobalState(price=100.0))
    spot.execute(Action("deposit", {"amount_in_notional": 1000.0}))
    spot.execute(Action("buy", {"amount_in_notional": 1000.0}))
    assert spot.internal_state.amount == pytest.approx(10 * (1 - BUY_BASIS_SPREAD))
    spot.execute(Action("sell", {"amount_in_product": spot.internal_state.amount}))
    assert spot.internal_state.cash == pytest.approx(1000 * (1 - BUY_BASIS_SPREAD) * (1 - SELL_BASIS_SPREAD))


def test_aave_hold_accrues_rate(cal, data):
    _, _, df = run("aave", "BTC", cal, START, END, data=data)
    period = data.loc[(data.index >= START) & (data.index < END)]
    expected = 1_000_000 * np.prod(1 + period["aave_rate"].iloc[1:])
    assert df["net_balance"].iloc[-1] == pytest.approx(expected, rel=1e-9)
