"""Шаг 7 конвейера: числа и таблицы для отчёта из results/ и data/processed/.

Пишет report/generated/numbers.tex (макросы \\num{ключ}) и таблицы
report/generated/*.tex, чтобы все числа в отчёте брались из файлов результатов.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd  # noqa: E402

from basisgate.config import COINS, PROCESSED_DIR, ROOT  # noqa: E402

RES = ROOT / "results"
OUT = ROOT / "report" / "generated"
STRAT_TEX = {"basis": "basis (бейзлайн)", "static": "статичное плечо", "aave": "Aave USDC",
             "gated": "basis + гейт", "basis_upper": "\\textit{basis с $\\alpha_U$}"}
PERIOD_TEX = {"IS": "подбор", "OOS": "проверка"}


def num(x: float, digits: int = 1) -> str:
    """Число в русской записи: десятичная запятая, тонкий пробел в тысячах."""
    s = f"{x:,.{digits}f}".replace(",", "\\,").replace(".", "{,}")
    return s.replace("-", "$-$")


def pct(x: float, digits: int = 1) -> str:
    return num(100 * x, digits)


class Numbers:
    def __init__(self):
        self.lines = ["% сгенерировано scripts/08_report_inputs.py — не редактировать"]

    def __setitem__(self, key: str, value: str):
        self.lines.append(f"\\expandafter\\def\\csname num@{key}\\endcsname{{{value}}}")

    def write(self, path: Path):
        path.write_text("\n".join(self.lines) + "\n")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    n = Numbers()

    manifest = json.loads((PROCESSED_DIR / "manifest.json").read_text())
    n["data-period"] = manifest["period"].split(" (")[0].replace("..", "--")
    n["aave-warmup-days"] = str(manifest["aave"]["warmup_days_backfilled"])
    for coin in COINS:
        m = manifest[coin]
        n[f"{coin}-rows"] = num(m["rows"], 0)
        n[f"{coin}-funding-missing"] = str(m["funding"]["missing_hours_zero_filled"])
        n[f"{coin}-hl-div-median"] = num(m["hl_4h_vs_binance_spot"]["median_abs_bps"], 1)
        n[f"{coin}-hl-div-p99"] = num(m["hl_4h_vs_binance_spot"]["p99_abs_bps"], 0)
        n[f"{coin}-hl-div-window"] = m["hl_4h_vs_binance_spot"]["window"].replace("..", "--")

    cal = json.loads((RES / "calibration.json").read_text())
    for coin in COINS:
        c = cal[coin]
        for key in ("sigma", "sigma_stressed", "alpha_star", "alpha_lower", "alpha_upper", "theta",
                    "alpha_star_slide17", "sigma_180d", "alpha_star_180d", "sigma_implied_by_slide17"):
            n[f"{coin}-{key}"] = num(c[key], 3 if key != "theta" else 4)
        for key in ("target_leverage", "min_leverage", "max_leverage"):
            n[f"{coin}-{key}"] = num(c[key], 2)
        n[f"{coin}-funding-is"] = pct(c["mean_funding_apr"])

    # основная таблица: подобранный гейт (бейзлайны совпадают с прогоном по умолчанию)
    tuned = pd.read_csv(RES / "comparison_tuned.csv")
    default = pd.read_csv(RES / "comparison_default.csv")
    for _, r in tuned.iterrows():
        k = f"{r.coin}-{r.period}-{r.strategy}"
        n[f"{k}-cagr"] = pct(r.cagr)
        n[f"{k}-fees"] = num(r.fees / 1000, 1)
        n[f"{k}-switches"] = str(int(r.switches))
        n[f"{k}-rebalances"] = str(int(r.rebalances))
        n[f"{k}-out"] = pct(1 - r.time_in_basis, 0)
        n[f"{k}-funding"] = num(r.funding_income / 1000, 0)
        if not pd.isna(r.alpha_mean):
            n[f"{k}-alpha"] = num(r.alpha_mean, 2)
    for _, r in default[default.strategy == "gated"].iterrows():
        k = f"{r.coin}-{r.period}-gated-default"
        n[f"{k}-cagr"] = pct(r.cagr)
        n[f"{k}-switches"] = str(int(r.switches))
        n[f"{k}-fees"] = num(r.fees / 1000, 0)

    rows = []
    for coin in COINS:
        for period in ("IS", "OOS"):
            for i, s in enumerate(("basis", "gated", "static", "aave", "basis_upper")):
                r = tuned[(tuned.coin == coin) & (tuned.period == period) & (tuned.strategy == s)].iloc[0]
                sharpe = "---" if s == "aave" or pd.isna(r.sharpe_ex_aave) else num(r.sharpe_ex_aave, 1)
                events = f"{int(r.rebalances)}/{int(r.liquidations)}/{int(r.switches)}" if s != "aave" else "---"
                head = f"{coin}, {PERIOD_TEX[period]}" if i == 0 else ""
                alpha = "---" if pd.isna(r.alpha_mean) else num(r.alpha_mean, 2)
                rows.append(f"{head} & {STRAT_TEX[s]} & {pct(r.cagr)} & {sharpe} & {pct(r.max_dd, 2)} & "
                            f"{num(r.fees / 1000, 1)} & {num(r.turnover, 1)} & {events} & {pct(r.time_in_basis, 0)} & "
                            f"{alpha} \\\\")
            rows.append("\\midrule" if (coin, period) != (COINS[-1], "OOS") else "")
    (OUT / "table_main.tex").write_text("\n".join(rows) + "\n")

    sel = json.loads((RES / "gate_selection.json").read_text())
    p = sel["selected"]
    n["grid-size"] = str(sel["grid_size"])
    n["gate-window-days"] = str(p["GATE_WINDOW_HOURS"] // 24)
    n["gate-hold-days"] = str(p["GATE_MIN_HOLD_HOURS"] // 24)
    n["gate-exit"] = pct(p["GATE_EXIT"], 0)
    n["gate-enter"] = pct(p["GATE_ENTER"], 0)
    n["gate-aave-weight"] = num(p["GATE_AAVE_WEIGHT"], 0)
    n["gate-is-cagr-mean"] = pct(sel["selected_is_cagr_mean"], 2)
    basis_is = tuned[(tuned.period == "IS") & (tuned.strategy == "basis")].set_index("coin")["cagr"]
    n["basis-is-cagr-mean"] = pct(basis_is.mean(), 2)
    grid = pd.read_csv(RES / "gate_grid.csv")
    for coin in COINS:
        g = grid[grid.coin == coin]
        n[f"{coin}-grid-beats-basis"] = str(int((g.cagr > basis_is[coin]).sum()))
    top_levels = sorted({r["_level"] for r in sel["top5"]})
    n["top5-levels"] = ", ".join(top_levels).replace("<", "$<$")

    s24 = json.loads((RES / "slide24_check.json").read_text())
    rows = []
    for window, label in (("mid_year", "07.2024--07.2025"), ("calendar_2024", "2024 (календарный)")):
        for coin in COINS:
            r = s24[window][coin]
            b, u = r["basis"], r["basis_upper"]
            rows.append(f"{label if coin == COINS[0] else ''} & {coin} & {pct(r['funding_apr_test'])} & "
                        f"{pct(b['apy_linear'])} & {b['rebalances']} & "
                        f"{pct(u['apy_linear'])} & {u['rebalances']} ({u['rebalances_lower']}+{u['rebalances_upper']}) & "
                        f"{pct(r['slide24']['apy'], 2)} & {r['slide24']['rebalances'].replace('-', '--')} \\\\")
    (OUT / "table_slide24.tex").write_text("\n".join(rows) + "\n")
    for window in s24:
        for coin in COINS:
            n[f"s24-{window}-{coin}-apy"] = pct(s24[window][coin]["basis"]["apy_linear"])

    sens = pd.read_csv(RES / "sensitivity_costs.csv")
    for _, r in sens.iterrows():
        n[f"sens-{r.coin}-{r.period}-{r.strategy}-{r.cost_multiplier:g}"] = pct(r.cagr)

    ep = pd.read_csv(RES / "low_funding_episodes.csv")
    n["episodes-total"] = str(len(ep))
    n["episodes-pay"] = str(int(ep.pays_off.sum()))
    n["episodes-median-days"] = num(ep.days.median(), 1)
    n["episodes-share-under-week"] = pct((ep.days < 7).mean(), 0)
    for coin in COINS:
        e = ep[ep.coin == coin]
        n[f"{coin}-episodes"] = str(len(e))
        n[f"{coin}-cycle-cost"] = pct(e.cycle_cost.iloc[0], 2)
    n.write(OUT / "numbers.tex")
    print(f"ok: {len(n.lines) - 1} чисел, таблицы в {OUT}")


if __name__ == "__main__":
    main()
