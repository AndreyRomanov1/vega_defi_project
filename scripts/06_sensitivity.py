"""Шаг 5 конвейера: чувствительность basis и гейта к издержкам (×0.5, ×1, ×2).

Параметры гейта не переподбираются: берутся из results/gate_params.json.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd  # noqa: E402

from basisgate.backtest import compute_metrics, load_calibration, load_hourly, run  # noqa: E402
from basisgate.config import COINS, IS_END, IS_START, OOS_END, OOS_START, ROOT  # noqa: E402

PERIODS = {"IS": (IS_START, IS_END), "OOS": (OOS_START, OOS_END)}
MULTIPLIERS = [0.5, 1.0, 2.0]


def main() -> None:
    gate = json.loads((ROOT / "results" / "gate_params.json").read_text())
    rows = []
    for coin in COINS:
        cal, data = load_calibration(coin), load_hourly(coin)
        for period, (start, end) in PERIODS.items():
            for k in MULTIPLIERS:
                for name in ("basis", "gated"):
                    strategy, result, df = run(name, coin, cal, start, end, data=data, cost_multiplier=k,
                                               gate=gate if name == "gated" else None)
                    m = compute_metrics(strategy, result, df)
                    rows.append({"coin": coin, "period": period, "cost_multiplier": k, "strategy": name,
                                 **{c: m[c] for c in ("cagr", "sharpe_ex_aave", "max_dd", "fees",
                                                      "rebalances", "switches")}})
    table = pd.DataFrame(rows)
    table.to_csv(ROOT / "results" / "sensitivity_costs.csv", index=False)
    print(table.pivot_table(index=["coin", "period", "cost_multiplier"], columns="strategy", values="cagr")
          .round(4).to_string())


if __name__ == "__main__":
    main()
