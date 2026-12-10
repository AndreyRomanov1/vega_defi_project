"""Сверка исходного basis с результатами basis_pitch (слайд 24).

На слайде: правило заморожено на данных 2023–2024 и применено вне выборки
к 2024–2025. Точные даты не указаны, поэтому проверяются два прочтения
(см. WINDOWS). Правило калибровки то же, что в основном эксперименте;
ничего не подгоняется под слайд.

Дополнительно — диагностический вариант без верхней границы α_U (по выводу
слайда 27 при издержках выше ~5 б.п. верхняя граница исчезает), чтобы
объяснить разницу в числе ребалансов. Это не новый бейзлайн.
"""
import json
import sys
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from basisgate.backtest import compute_metrics, load_hourly, run  # noqa: E402
from basisgate.calibration import calibrate  # noqa: E402
from basisgate.config import COINS, ROOT  # noqa: E402

# Период на слайде указан как «2023–2024 → 2024–2025»; проверяем два прочтения:
# годовые окна со сдвигом на полгода и календарный 2024 год
WINDOWS = {
    "mid_year": (datetime(2023, 7, 1, tzinfo=timezone.utc), datetime(2024, 7, 1, tzinfo=timezone.utc),
                 datetime(2025, 7, 1, tzinfo=timezone.utc)),
    "calendar_2024": (datetime(2023, 6, 8, tzinfo=timezone.utc), datetime(2024, 1, 1, tzinfo=timezone.utc),
                      datetime(2025, 1, 1, tzinfo=timezone.utc)),
}
SLIDE24 = {"BTC": {"apy": 0.2077, "rebalances": "5"}, "ETH": {"apy": 0.1825, "rebalances": "6-7"}}


def check_window(cal_start, test_start, test_end) -> dict:
    out = {"calibration_window": f"{cal_start:%Y-%m-%d}..{test_start:%Y-%m-%d}",
           "test_window": f"{test_start:%Y-%m-%d}..{test_end:%Y-%m-%d}"}
    for coin in COINS:
        data = load_hourly(coin)
        cal_data = data.loc[(data.index >= cal_start) & (data.index < test_start)]
        cal = calibrate(coin, cal_data["price"], cal_data["funding_rate"])
        res = {"slide24": SLIDE24[coin], "alpha_star": cal.alpha_star,
               "alpha_lower": cal.alpha_lower, "alpha_upper": cal.alpha_upper}
        for label, c in [("basis", cal), ("basis_no_upper", replace(cal, alpha_upper=1.0 - 1e-12))]:
            strategy, result, df = run("basis", coin, c, test_start, test_end, data=data)
            m = compute_metrics(strategy, result, df)
            years = (df.index[-1] - df.index[0]).total_seconds() / (365 * 24 * 3600)
            m["apy_linear"] = (df["net_balance"].iloc[-1] / df["net_balance"].iloc[0] - 1) / years
            res[label] = m
        res["funding_apr_test"] = float(data.loc[(data.index >= test_start) & (data.index < test_end),
                                                 "funding_rate"].mean() * 365 * 24)
        res["price_change_test"] = float(data.loc[data.index < test_end, "price"].iloc[-1]
                                         / data.loc[test_start, "price"] - 1)
        out[coin] = res
        print(coin, json.dumps({k: (round(v, 4) if isinstance(v, float) else v) for k, v in res.items()
                                if not isinstance(v, dict)}),
              {lab: {k: round(res[lab][k], 4) for k in ("apy_linear", "cagr", "rebalances",
                                                        "rebalances_lower", "rebalances_upper", "max_dd")}
               for lab in ("basis", "basis_no_upper")})
    return out


def main() -> None:
    out = {}
    for name, window in WINDOWS.items():
        print(name)
        out[name] = check_window(*window)
    (ROOT / "results" / "slide24_check.json").write_text(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
