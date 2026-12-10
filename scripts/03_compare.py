"""Шаг 3 конвейера: сравнение четырёх стратегий на периодах подбора и проверки.

Параметры гейта — по умолчанию (GatedBasisParams) либо из results/gate_params.json,
если подбор уже выполнен.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd  # noqa: E402

from basisgate.backtest import STRATEGY_NAMES, compute_metrics, load_hourly, run  # noqa: E402
from basisgate.calibration import AlphaCalibration  # noqa: E402
from basisgate.config import COINS, IS_END, IS_START, OOS_END, OOS_START, ROOT  # noqa: E402

PERIODS = {"IS": (IS_START, IS_END), "OOS": (OOS_START, OOS_END)}


def load_calibration(coin: str) -> AlphaCalibration:
    raw = json.loads((ROOT / "results" / "calibration.json").read_text())[coin]
    fields = AlphaCalibration.__dataclass_fields__
    return AlphaCalibration(**{k: v for k, v in raw.items() if k in fields})


def main(tag: str = "default", gate_params: dict | None = None) -> pd.DataFrame:
    rows = []
    for coin in COINS:
        cal = load_calibration(coin)
        data = load_hourly(coin)
        for period, (start, end) in PERIODS.items():
            for name in STRATEGY_NAMES:
                strategy, result, df = run(name, coin, cal, start, end, data=data,
                                           gate=gate_params if name == "gated" else None)
                rows.append({"coin": coin, "period": period, "strategy": name,
                             **compute_metrics(strategy, result, df)})
                print(coin, period, name, "ok", flush=True)
    table = pd.DataFrame(rows)
    out = ROOT / "results" / f"comparison_{tag}.csv"
    table.to_csv(out, index=False)
    return table


if __name__ == "__main__":
    params_path = ROOT / "results" / "gate_params.json"
    gate = json.loads(params_path.read_text()) if params_path.exists() else None
    t = main("tuned" if gate else "default", gate)
    with pd.option_context("display.width", 200, "display.max_columns", 20):
        print(t.round(4).to_string(index=False))
