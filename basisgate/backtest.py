"""Сборка наблюдений, прогон стратегий и метрики."""
import json
import math
from datetime import datetime

import numpy as np
import pandas as pd

from fractal.core.base import Observation
from fractal.core.entities import AaveGlobalState, HyperliquidGlobalState, UniswapV3SpotGlobalState

from basisgate.calibration import HL_MAX_LEVERAGE, AlphaCalibration
from basisgate.config import PROCESSED_DIR, ROOT
from basisgate.strategies import (
    AaveHoldStrategy, AaveParams, BandBasisStrategy, BasisParams, GatedBasisParams, GatedBasisStrategy,
)

INITIAL_BALANCE = 1_000_000.0
# основные варианты: коридор [α_L, α_U] по рецепту basis_pitch (слайд 27)
STRATEGY_NAMES = ("basis", "static", "aave", "gated")
# дополнительный анализ: коридор без α_U; гейт на нём подобран отдельно (повторный подбор)
EXTRA_NAMES = ("basis_noupper", "gated_noupper")
# параметры гейта для каждого варианта (результат scripts/05_tune_gate.py)
GATE_PARAM_FILES = {"gated": "gate_params.json", "gated_noupper": "gate_params_noupper.json"}


def load_gate_params(name: str) -> dict | None:
    """Подобранные параметры гейта для варианта ``name`` или None, если подбора ещё не было."""
    path = ROOT / "results" / GATE_PARAM_FILES[name]
    return json.loads(path.read_text()) if path.exists() else None


def load_calibration(coin: str) -> AlphaCalibration:
    """Калибровка из results/calibration.json (результат scripts/02_calibrate.py)."""
    raw = json.loads((ROOT / "results" / "calibration.json").read_text())[coin]
    fields = AlphaCalibration.__dataclass_fields__
    return AlphaCalibration(**{k: v for k, v in raw.items() if k in fields})


def load_hourly(coin: str) -> pd.DataFrame:
    return pd.read_csv(PROCESSED_DIR / f"{coin}_1h.csv", index_col=0, parse_dates=True)


def build_observations(data: pd.DataFrame, entities: set[str]) -> list[Observation]:
    """Наблюдения только с теми сущностями, что зарегистрированы у стратегии.

    Цена Binance spot подаётся и как цена спота, и как mark price perp.
    """
    obs = []
    for ts, row in zip(data.index, data.itertuples(index=False)):
        states = {}
        if "SPOT" in entities:
            states["SPOT"] = UniswapV3SpotGlobalState(price=row.price)
        if "HEDGE" in entities:
            states["HEDGE"] = HyperliquidGlobalState(mark_price=row.price, funding_rate=row.funding_rate)
        if "AAVE" in entities:
            states["AAVE"] = AaveGlobalState(collateral_price=1.0, debt_price=1.0, lending_rate=row.aave_rate)
        obs.append(Observation(timestamp=ts.to_pydatetime(), states=states))
    return obs


def make_strategy(name: str, coin: str, cal: AlphaCalibration, cost_multiplier: float = 1.0,
                  gate: dict | None = None):
    common = dict(
        TARGET_LEVERAGE=cal.target_leverage,
        INITIAL_BALANCE=INITIAL_BALANCE,
        HL_MAX_LEVERAGE=HL_MAX_LEVERAGE[coin],
        COST_MULTIPLIER=cost_multiplier,
    )
    # коридор по плечу: ребаланс при L > L(α_L) и, если есть α_U, при L < L(α_U)
    band = dict(MIN_LEVERAGE=cal.min_leverage, MAX_LEVERAGE=cal.max_leverage)
    band_noupper = dict(MIN_LEVERAGE=0.0, MAX_LEVERAGE=cal.max_leverage)
    if name == "basis":
        return BandBasisStrategy(params=BasisParams(**common, **band))
    if name == "basis_noupper":
        return BandBasisStrategy(params=BasisParams(**common, **band_noupper))
    if name == "static":
        # без ребалансировки: коридор по плечу [0, ∞), переоткрытие только после ликвидации
        return BandBasisStrategy(params=BasisParams(**common, MIN_LEVERAGE=0.0, MAX_LEVERAGE=math.inf))
    if name == "aave":
        return AaveHoldStrategy(params=AaveParams(INITIAL_BALANCE=INITIAL_BALANCE))
    if name == "gated":
        return GatedBasisStrategy(params=GatedBasisParams(**common, **band, **(gate or {})))
    if name == "gated_noupper":
        return GatedBasisStrategy(params=GatedBasisParams(**common, **band_noupper, **(gate or {})))
    raise ValueError(name)


def run(name: str, coin: str, cal: AlphaCalibration, start: datetime, end: datetime,
        data: pd.DataFrame | None = None, cost_multiplier: float = 1.0, gate: dict | None = None):
    """Прогон одной стратегии на [start, end). Возвращает (стратегия, DataFrame результата)."""
    data = load_hourly(coin) if data is None else data
    period = data.loc[(data.index >= start) & (data.index < end)]
    strategy = make_strategy(name, coin, cal, cost_multiplier, gate)
    if isinstance(strategy, GatedBasisStrategy):
        warmup = data.loc[data.index < start, "funding_rate"]
        strategy.seed_funding(warmup.iloc[-strategy._params.GATE_WINDOW_HOURS:])
    entities = set(strategy.get_all_available_entities())
    result = strategy.run(build_observations(period, entities))
    df = result.to_dataframe().set_index("timestamp")
    df["aave_apy"] = period["aave_apy"].values
    df["funding_rate"] = period["funding_rate"].values
    df["price"] = period["price"].values
    return strategy, result, df


def compute_metrics(strategy, result, df: pd.DataFrame) -> dict:
    nav = df["net_balance"]
    years = (nav.index[-1] - nav.index[0]).total_seconds() / (365 * 24 * 3600)
    total_return = nav.iloc[-1] / nav.iloc[0] - 1

    # дневные доходности сверх безрисковой ставки Aave
    daily_nav = nav.resample("D").last()
    daily_ret = daily_nav.pct_change().dropna()
    rf = ((1 + df["aave_apy"].resample("D").last()) ** (1 / 365) - 1).reindex(daily_ret.index)
    excess = daily_ret - rf
    sd = excess.std()
    sharpe = float(excess.mean() / sd * np.sqrt(365)) if sd > 1e-12 else float("nan")

    drawdown = nav / nav.cummax() - 1
    lib = result.get_metrics(df.reset_index())

    out = {
        "net_pnl": float(nav.iloc[-1] - nav.iloc[0]),
        "cagr": float((1 + total_return) ** (1 / years) - 1),
        "vol": float(daily_ret.std() * np.sqrt(365)),
        "sharpe_ex_aave": sharpe,
        "max_dd": float(drawdown.min()),
        "fees": float(lib.fees_paid),
        "turnover": float(lib.turnover),
        "rebalances": getattr(strategy, "n_rebalances", 0),
        "liquidations": getattr(strategy, "n_liquidations", 0),
        "rebalances_lower": getattr(strategy, "n_lower", 0),
        "rebalances_upper": getattr(strategy, "n_upper", 0),
        "switches": getattr(strategy, "n_switches", 0),
    }
    if "HEDGE_balance" in df:
        # funding за час t начисляется на позицию, открытую на конец часа t−1
        size_col = "HEDGE_positions_0_amount"
        size = df[size_col].fillna(0.0).shift(1).fillna(0.0) if size_col in df else 0.0
        out["funding_income"] = float((-size * df["price"] * df["funding_rate"]).sum())
        in_basis = df["SPOT_amount"] > 0
        out["time_in_basis"] = float(in_basis.mean())
        # средняя доля маржи α за часы в базисе: чем выше, тем больше капитала простаивает
        alpha = df["HEDGE_balance"] / (df["HEDGE_balance"] + df["SPOT_balance"])
        out["alpha_mean"] = float(alpha[in_basis].mean())
    else:
        out["funding_income"] = 0.0
        out["time_in_basis"] = 0.0
        out["alpha_mean"] = float("nan")
    return out
