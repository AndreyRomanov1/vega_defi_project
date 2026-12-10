"""Шаг 8 конвейера: числа и таблицы для отчёта из results/ и data/processed/.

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
STRAT_TEX = {"basis": "basis (бейзлайн)", "gated": "basis + гейт", "static": "статичное плечо",
             "aave": "Aave USDC"}
PERIOD_TEX = {"IS": "подбор", "OOS": "проверка"}


def num(x: float, digits: int = 1) -> str:
    """Число в русской записи: десятичная запятая, тонкий пробел в тысячах."""
    s = f"{x:,.{digits}f}".replace(",", "\\,").replace(".", "{,}")
    return s.replace("-", "$-$")


def pct(x: float, digits: int = 1) -> str:
    return num(100 * x, digits)


def days_word(n: int) -> str:
    """«1 день», «2 дня», «21 день», «30 дней»."""
    if n % 10 == 1 and n % 100 != 11:
        return f"{n}~день"
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return f"{n}~дня"
    return f"{n}~дней"


class Numbers:
    def __init__(self):
        self.lines = ["% сгенерировано scripts/08_report_inputs.py — не редактировать"]

    def __setitem__(self, key: str, value: str):
        self.lines.append(f"\\expandafter\\def\\csname num@{key}\\endcsname{{{value}}}")

    def write(self, path: Path):
        path.write_text("\n".join(self.lines) + "\n")


def data_numbers(n: Numbers) -> None:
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


def calibration_numbers(n: Numbers) -> None:
    cal = json.loads((RES / "calibration.json").read_text())
    for coin in COINS:
        c = cal[coin]
        for key in ("sigma", "sigma_stressed", "alpha_star", "alpha_lower", "alpha_upper", "alpha_star_slide17",
                    "sigma_180d", "alpha_star_180d", "sigma_implied_by_slide17"):
            n[f"{coin}-{key}"] = num(c[key], 3)
        for key in ("target_leverage", "min_leverage", "max_leverage"):
            n[f"{coin}-{key}"] = num(c[key], 2)
        n[f"{coin}-funding-is"] = pct(c["mean_funding_apr"])


def comparison_numbers(n: Numbers) -> pd.DataFrame:
    tuned = pd.read_csv(RES / "comparison_tuned.csv")
    default = pd.read_csv(RES / "comparison_default.csv")
    for _, r in tuned.iterrows():
        k = f"{r.coin}-{r.period}-{r.strategy}"
        n[f"{k}-cagr"] = pct(r.cagr)
        n[f"{k}-pnl"] = num(r.net_pnl / 1000, 0)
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

    rows = []
    for coin in COINS:
        for period in ("IS", "OOS"):
            rows.append(f"\\multicolumn{{10}}{{l}}{{\\textbf{{{coin}, {PERIOD_TEX[period]}}}}} \\\\")
            for s in ("basis", "gated", "static", "aave"):
                r = tuned[(tuned.coin == coin) & (tuned.period == period) & (tuned.strategy == s)].iloc[0]
                sharpe = "---" if s == "aave" else num(r.sharpe_ex_aave, 1)
                events = "---" if s == "aave" else f"{int(r.rebalances)}/{int(r.liquidations)}/{int(r.switches)}"
                alpha = "---" if pd.isna(r.alpha_mean) else num(r.alpha_mean, 2)
                rows.append(f"\\quad {STRAT_TEX[s]} & {num(r.net_pnl / 1000, 0)} & {pct(r.cagr)} & {sharpe} & "
                            f"{pct(r.max_dd, 2)} & {num(r.fees / 1000, 1)} & {num(r.turnover, 1)} & {events} & "
                            f"{pct(r.time_in_basis, 0)} & {alpha} \\\\")
    (OUT / "table_main.tex").write_text("\n".join(rows) + "\n")
    return tuned


def selection_numbers(n: Numbers, tuned: pd.DataFrame) -> None:
    for suffix, tag in (("", "gate"), ("_noupper", "gate-noupper")):
        sel = json.loads((RES / f"gate_selection{suffix}.json").read_text())
        p = sel["selected"]
        n[f"{tag}-window"] = days_word(p["GATE_WINDOW_HOURS"] // 24)
        n[f"{tag}-window-days"] = str(p["GATE_WINDOW_HOURS"] // 24)
        n[f"{tag}-hold"] = days_word(p["GATE_MIN_HOLD_HOURS"] // 24)
        n[f"{tag}-exit"] = pct(p["GATE_EXIT"], 0)
        n[f"{tag}-enter"] = pct(p["GATE_ENTER"], 0)
        n[f"{tag}-aave-weight"] = num(p["GATE_AAVE_WEIGHT"], 0)
        n[f"{tag}-is-cagr-mean"] = pct(sel["selected_is_cagr_mean"], 2)
        n[f"{tag}-top5-levels"] = ", ".join(sorted({r["_level"] for r in sel["top5"]})).replace("<", "$<$")
        n["grid-size"] = str(sel["grid_size"])
        base = "basis" if suffix == "" else "basis_noupper"
        basis_is = tuned[(tuned.period == "IS") & (tuned.strategy == base)].set_index("coin")["cagr"]
        n[f"{tag}-basis-is-cagr-mean"] = pct(basis_is.mean(), 2)
        grid = pd.read_csv(RES / f"gate_grid{suffix}.csv")
        for coin in COINS:
            g = grid[grid.coin == coin]
            n[f"{tag}-{coin}-grid-beats-basis"] = str(int((g.cagr > basis_is[coin]).sum()))


def slide24_numbers(n: Numbers) -> None:
    s24 = json.loads((RES / "slide24_check.json").read_text())
    rows = []
    for window, label in (("mid_year", "07.2024--07.2025"), ("calendar_2024", "2024")):
        n[f"s24-{window}-cal-window"] = s24[window]["calibration_window"].replace("..", "--")
        for coin in COINS:
            r = s24[window][coin]
            b, u = r["basis"], r["basis_noupper"]
            rows.append(f"{label if coin == COINS[0] else ''} & {coin} & {pct(r['funding_apr_test'])} & "
                        f"{pct(b['apy_linear'])} & {b['rebalances']} ({b['rebalances_lower']}+{b['rebalances_upper']}) & "
                        f"{pct(b['max_dd'], 2)} & {pct(u['apy_linear'])} & {u['rebalances']} & "
                        f"{pct(r['slide24']['apy'], 2)} & {r['slide24']['rebalances'].replace('-', '--')} \\\\")
            n[f"s24-{window}-{coin}-apy"] = pct(b["apy_linear"])
            n[f"s24-{window}-{coin}-rebalances"] = str(b["rebalances"])
            n[f"s24-{window}-{coin}-noupper-rebalances"] = str(u["rebalances"])
    (OUT / "table_slide24.tex").write_text("\n".join(rows) + "\n")


def extra_numbers(n: Numbers, tuned: pd.DataFrame) -> None:
    rob = json.loads((RES / "robustness.json").read_text())
    for key, v in rob["intrabar"].items():
        n[f"intrabar-{key}"] = str(v["hours"])
    n["intrabar-times"] = ", ".join(sorted({t[:10] for v in rob["intrabar"].values() for t in v["times"]}))
    n["intrabar-oos-total"] = str(sum(v["hours"] for k, v in rob["intrabar"].items() if "-OOS-" in k))
    b = rob["bootstrap"]
    n["boot-n"] = num(b["n_boot"], 0)
    for coin in COINS:
        for pair in ("main", "noupper"):
            r = b[f"{coin}-{pair}"]
            n[f"boot-{coin}-{pair}-mean"] = pct(r["mean_annual"], 2)
            for blk in (7, 14):
                lo, hi = r[f"ci_{blk}d"]
                n[f"boot-{coin}-{pair}-ci{blk}"] = f"[{pct(lo, 2)}; {pct(hi, 2)}]"

    names = {"basis_noupper": "basis без $\\alpha_U$", "gated_noupper": "гейт без $\\alpha_U$"}
    pair_of = {"gated_noupper": "noupper"}
    rows = []
    for coin in COINS:
        g = tuned[(tuned.coin == coin) & (tuned.period == "OOS")].set_index("strategy")
        for i, s in enumerate(names):
            x = g.loc[s]
            ci = ""
            if s in pair_of:
                lo, hi = b[f"{coin}-{pair_of[s]}"]["ci_14d"]
                ci = f"[{pct(lo, 2)}; {pct(hi, 2)}]"
            rows.append(f"{coin if i == 0 else ''} & {names[s]} & {pct(x.cagr)} & {num(x.alpha_mean, 2)} & "
                        f"{num(x.funding_income / 1000, 0)} & {pct(1 - x.time_in_basis, 0)} & {ci} \\\\")
    (OUT / "table_extra.tex").write_text("\n".join(rows) + "\n")

    ep = pd.read_csv(RES / "low_funding_episodes.csv")
    for trig, tag in (("aave", "aave"), ("funding<0", "neg")):
        e = ep[ep.trigger == trig]
        n[f"ep-{tag}-total"] = str(len(e))
        n[f"ep-{tag}-pay"] = str(int(e.pays_off.sum()))
        n[f"ep-{tag}-median-days"] = num(e.days.median(), 1)
        n[f"ep-{tag}-max-days"] = num(e.days.max(), 0)
        n[f"ep-{tag}-share-under-week"] = pct((e.days < 7).mean(), 0)
    for coin in COINS:
        n[f"{coin}-cycle-cost"] = pct(ep[ep.coin == coin].cycle_cost.iloc[0], 2)

    sens = pd.read_csv(RES / "sensitivity_costs.csv")
    for _, r in sens.iterrows():
        n[f"sens-{r.coin}-{r.period}-{r.strategy}-{r.cost_multiplier:g}"] = pct(r.cagr)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    n = Numbers()
    data_numbers(n)
    calibration_numbers(n)
    tuned = comparison_numbers(n)
    selection_numbers(n, tuned)
    slide24_numbers(n)
    extra_numbers(n, tuned)
    n.write(OUT / "numbers.tex")
    print(f"ok: {len(n.lines) - 1} чисел, таблицы в {OUT}")


if __name__ == "__main__":
    main()
