"""Шаг 3 конвейера: сравнение четырёх стратегий на периодах подбора и проверки.

Всегда строится таблица с параметрами гейта по умолчанию (GatedBasisParams);
если подбор уже выполнен (results/gate_params.json), то и с подобранными.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd  # noqa: E402

from basisgate.backtest import ROBUSTNESS_NAMES, STRATEGY_NAMES, compute_metrics, load_calibration, load_hourly, run  # noqa: E402
from basisgate.config import COINS, IS_END, IS_START, OOS_END, OOS_START, ROOT  # noqa: E402

PERIODS = {"IS": (IS_START, IS_END), "OOS": (OOS_START, OOS_END)}


def main(tag: str = "default", gate_params: dict | None = None) -> pd.DataFrame:
    rows = []
    for coin in COINS:
        cal = load_calibration(coin)
        data = load_hourly(coin)
        for period, (start, end) in PERIODS.items():
            for name in STRATEGY_NAMES + ROBUSTNESS_NAMES:
                strategy, result, df = run(name, coin, cal, start, end, data=data,
                                           gate=gate_params if name.startswith("gated") else None)
                rows.append({"coin": coin, "period": period, "strategy": name,
                             **compute_metrics(strategy, result, df)})
                print(coin, period, name, "ok", flush=True)
    table = pd.DataFrame(rows)
    out = ROOT / "results" / f"comparison_{tag}.csv"
    table.to_csv(out, index=False)
    return table


if __name__ == "__main__":
    tables = {"default": main("default")}
    params_path = ROOT / "results" / "gate_params.json"
    if params_path.exists():
        tables["tuned"] = main("tuned", json.loads(params_path.read_text()))
    with pd.option_context("display.width", 250, "display.max_columns", 30):
        for tag, t in tables.items():
            print(tag)
            print(t.round(4).to_string(index=False))
