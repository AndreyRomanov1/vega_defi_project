"""Шаг 7 конвейера: внутричасовые пересечения барьера ликвидации и значимость разницы гейт − basis.

1. Ликвидация в бэктесте проверяется по open часа. Здесь для каждого часа с открытой
   позицией цена ликвидации шорта (формула HyperliquidEntity по состоянию после
   действий часа t) сравнивается с high того же часа на Binance: пересечение означает,
   что внутри часа позиция могла быть ликвидирована, хотя бэктест этого не увидел.
2. Блочный бутстрэп дневных разностей доходностей гейта и basis на проверке:
   циклические блоки 7 и 14 дней (funding автокоррелирован), 95% интервал
   годовой разницы (среднее дневной разности × 365).
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from basisgate.backtest import load_calibration, load_gate_params, load_hourly, run  # noqa: E402
from basisgate.config import COINS, IS_END, IS_START, OOS_END, OOS_START, ROOT  # noqa: E402

PERIODS = {"IS": (IS_START, IS_END), "OOS": (OOS_START, OOS_END)}
PAIRS = {"main": ("gated", "basis"), "noupper": ("gated_noupper", "basis_noupper")}
BLOCK_DAYS = [7, 14]
N_BOOT = 10_000
SEED = 0


def liquidation_price(df: pd.DataFrame) -> pd.Series:
    """Цена ликвидации позиции на конец каждого часа (NaN без позиции)."""
    size = df["HEDGE_positions_0_amount"]
    entry = df["HEDGE_positions_0_entry_price"]
    mmr = 1.0 / (2.0 * df["HEDGE_positions_0_max_leverage"])
    side = np.sign(size)
    return (size * entry - df["HEDGE_collateral"]) / (size * (1.0 - mmr * side))


def intrabar_crossings(df: pd.DataFrame, high: pd.Series) -> dict:
    liq = liquidation_price(df)
    has_pos = df["HEDGE_positions_0_amount"].fillna(0.0) < 0
    hi = high.reindex(df.index)
    crossed = has_pos & (hi >= liq)
    episodes = int((crossed & ~crossed.shift(fill_value=False)).sum())
    headroom = (liq[has_pos] / hi[has_pos] - 1).min()
    return {"hours": int(crossed.sum()), "episodes": episodes, "min_headroom": float(headroom),
            "times": [f"{t:%Y-%m-%d %H:%M}" for t in df.index[crossed]]}


def daily_returns(df: pd.DataFrame) -> pd.Series:
    return df["net_balance"].resample("D").last().pct_change().dropna()


def block_bootstrap_ci(d: np.ndarray, block: int, rng: np.random.Generator) -> tuple[float, float]:
    """Циклический блочный бутстрэп среднего; возвращает 95% интервал годовой величины."""
    n = len(d)
    n_blocks = int(np.ceil(n / block))
    starts = rng.integers(0, n, size=(N_BOOT, n_blocks))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]).reshape(N_BOOT, -1)[:, :n] % n
    means = d[idx].mean(axis=1) * 365
    return float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


def main() -> None:
    gates = {name: load_gate_params(name) for name in ("gated", "gated_noupper")}
    out = {"intrabar": {}, "bootstrap": {"n_boot": N_BOOT, "seed": SEED, "period": "OOS"}}
    rng = np.random.default_rng(SEED)
    for coin in COINS:
        cal, data = load_calibration(coin), load_hourly(coin)
        runs = {}
        for period, (start, end) in PERIODS.items():
            for name in ("basis", "gated", "basis_noupper", "gated_noupper"):
                runs[period, name] = run(name, coin, cal, start, end, data=data, gate=gates.get(name))[2]
            for name in ("basis", "gated"):
                out["intrabar"][f"{coin}-{period}-{name}"] = intrabar_crossings(runs[period, name], data["high"])
        for pair, (g, b) in PAIRS.items():
            d = (daily_returns(runs["OOS", g]) - daily_returns(runs["OOS", b])).values
            res = {"mean_annual": float(d.mean() * 365), "n_days": len(d)}
            for block in BLOCK_DAYS:
                lo, hi = block_bootstrap_ci(d, block, rng)
                res[f"ci_{block}d"] = [lo, hi]
            out["bootstrap"][f"{coin}-{pair}"] = res
    (ROOT / "results" / "robustness.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
