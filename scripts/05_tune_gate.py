"""Шаг 4 конвейера: подбор параметров гейта на периоде подбора.

Критерий выбора зафиксирован до прогона на проверке (см. CRITERION):
один набор параметров для BTC и ETH, максимизирующий средний CAGR
на периоде подбора; при равенстве — меньше переключений.
Результат — results/gate_grid*.csv и results/gate_params*.json; период
проверки этот скрипт не трогает.

Аргумент — коридор: ``upper`` (основной, [α_L, α_U]; выбор зафиксирован в коммите
48bc903 до прогона на проверке) или ``noupper`` (дополнительный анализ без α_U;
подбор повторён после того, как результаты проверки основного варианта были известны).
"""
import itertools
import json
import sys
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd  # noqa: E402

from basisgate.backtest import compute_metrics, load_calibration, load_hourly, run  # noqa: E402
from basisgate.config import COINS, IS_END, IS_START, ROOT  # noqa: E402

CRITERION = ("Один набор параметров для BTC и ETH с максимальным средним CAGR на периоде "
             "подбора (2023-07-01..2025-07-01); при равенстве — меньше переключений. "
             "Зафиксирован до прогона на периоде проверки.")
# Добавлено после просмотра сетки на периоде подбора (точные ничьи, когда
# минимальное время в состоянии не срабатывает), но до прогона на проверке
TIE_BREAK = "Если CAGR и число переключений совпадают — меньшее минимальное время в состоянии."

WINDOW_DAYS = [7, 14, 21, 30]
MIN_HOLD_DAYS = [1, 7, 14, 30, 60]
# уровень выхода: (вес Aave w, порог τ_out) — от уровня Aave вниз до «только отрицательный funding»
EXIT_LEVELS = {"aave": (1.0, 0.0), "aave-2%": (1.0, -0.02), "aave-4%": (1.0, -0.04), "funding<0": (0.0, 0.0)}
HYSTERESIS = [0.02, 0.05]
CORRIDORS = {"upper": ("gated", ""), "noupper": ("gated_noupper", "_noupper")}


def grid() -> list[dict]:
    cells = []
    for w_days, hold_days, (level, (weight, exit_)), hyst in itertools.product(
            WINDOW_DAYS, MIN_HOLD_DAYS, EXIT_LEVELS.items(), HYSTERESIS):
        cells.append({"GATE_WINDOW_HOURS": w_days * 24, "GATE_MIN_HOLD_HOURS": hold_days * 24,
                      "GATE_AAVE_WEIGHT": weight, "GATE_EXIT": exit_, "GATE_ENTER": exit_ + hyst,
                      "_level": level})
    return cells


def evaluate(args) -> dict:
    name, coin, cell = args
    gate = {k: v for k, v in cell.items() if not k.startswith("_")}
    strategy, result, df = run(name, coin, load_calibration(coin), IS_START, IS_END,
                               data=load_hourly(coin), gate=gate)
    m = compute_metrics(strategy, result, df)
    return {"coin": coin, **cell, **{k: m[k] for k in ("cagr", "sharpe_ex_aave", "max_dd", "fees",
                                                      "switches", "time_in_basis")}}


def main(corridor: str) -> None:
    name, suffix = CORRIDORS[corridor]
    cells = grid()
    tasks = [(name, coin, cell) for coin in COINS for cell in cells]
    with Pool() as pool:
        rows = pool.map(evaluate, tasks, chunksize=4)
    table = pd.DataFrame(rows)
    table.to_csv(ROOT / "results" / f"gate_grid{suffix}.csv", index=False)

    keys = ["GATE_WINDOW_HOURS", "GATE_MIN_HOLD_HOURS", "GATE_AAVE_WEIGHT", "GATE_EXIT", "GATE_ENTER", "_level"]
    summary = (table.groupby(keys)
               .agg(cagr_mean=("cagr", "mean"), switches=("switches", "sum"))
               .reset_index()
               .sort_values(["cagr_mean", "switches", "GATE_MIN_HOLD_HOURS"], ascending=[False, True, True],
                            kind="stable"))
    best = summary.iloc[0]
    params = {k: (float(best[k]) if isinstance(best[k], float) else int(best[k]))
              for k in keys if not k.startswith("_")}
    (ROOT / "results" / f"gate_params{suffix}.json").write_text(json.dumps(params, indent=2))
    selection = {"criterion": CRITERION, "tie_break": TIE_BREAK, "grid_size": len(cells), "selected": params,
                 "selected_exit_level": best["_level"], "selected_is_cagr_mean": float(best["cagr_mean"]),
                 "top5": summary.head(5).to_dict(orient="records")}
    (ROOT / "results" / f"gate_selection{suffix}.json").write_text(json.dumps(selection, indent=2, ensure_ascii=False))
    print(json.dumps(selection, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "upper")
