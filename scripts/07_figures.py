"""Шаг 6 конвейера: графики для отчёта (report/figures/*.pdf) и сводка эпизодов низкого funding.

Эпизод низкого funding — непрерывный отрезок, где сигнал (окно — подобранное) ниже
нуля, для двух триггеров: «carry ниже Aave» (w = 1: (1 − α*)·f̄_t − r_t < 0) и
фактический триггер выбранного гейта (w = 0: f̄_t < 0). Для каждого эпизода
считается фактическое (ex post) преимущество Aave над basis-carry
Δ = mean(r − (1 − α*)·f) и сравнивается с порогом окупаемости цикла выход+вход:
выход окупается, если Δ · T > C, где C — стоимость цикла в долях капитала.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from basisgate.backtest import STRATEGY_NAMES, load_calibration, load_hourly, run  # noqa: E402
from basisgate.config import COINS, HOURS_PER_YEAR, IS_END, IS_START, OOS_END, OOS_START, ROOT  # noqa: E402
from basisgate.strategies import BUY_BASIS_SPREAD, HL_TAKER_FEE, SELL_BASIS_SPREAD  # noqa: E402

FIG_DIR = ROOT / "report" / "figures"
PERIODS = {"IS": (IS_START, IS_END), "OOS": (OOS_START, OOS_END)}

# категориальная палитра (проверена валидатором dataviz; цвета 3–4 ниже 3:1 —
# поэтому у линий разные стили и есть легенда)
COLORS = {"basis": "#2a78d6", "static": "#eb6834", "aave": "#1baf7a", "gated": "#eda100"}
STYLES = {"basis": "-", "static": "--", "aave": ":", "gated": "-."}
LABELS = {"basis": "basis (бейзлайн)", "static": "статичное плечо", "aave": "Aave USDC", "gated": "basis + гейт"}
PERIOD_COLORS = {"IS": "#2a78d6", "OOS": "#eb6834"}
PERIOD_LABELS = {"IS": "подбор", "OOS": "проверка"}
INK, MUTED, GRID = "#0b0b0b", "#52514e", "#e4e3df"

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 8, "axes.titlesize": 8.5, "axes.labelsize": 8,
    "axes.edgecolor": MUTED, "axes.labelcolor": INK, "xtick.color": MUTED, "ytick.color": MUTED,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6, "axes.spines.top": False,
    "axes.spines.right": False, "legend.frameon": False, "lines.linewidth": 1.3,
})


def cycle_cost(alpha: float, k: float = 1.0) -> float:
    """Стоимость выхода и повторного входа в долях капитала."""
    return (1 - alpha) * k * (SELL_BASIS_SPREAD + BUY_BASIS_SPREAD + 2 * HL_TAKER_FEE)


def save(fig, name: str) -> None:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    # без даты создания, чтобы PDF воспроизводился побайтно
    fig.savefig(FIG_DIR / f"{name}.pdf", bbox_inches="tight", metadata={"CreationDate": None})
    fig.savefig(FIG_DIR / f"{name}.png", dpi=150, bbox_inches="tight")
    plt.close(fig)


def equity_curves(runs: dict) -> None:
    fig, axes = plt.subplots(2, 2, figsize=(6.6, 2.7), sharey="row")
    for i, coin in enumerate(COINS):
        for j, period in enumerate(PERIODS):
            ax = axes[i, j]
            for name in STRATEGY_NAMES:
                nav = runs[coin, period, name]["net_balance"]
                ax.plot(nav.index, (nav / nav.iloc[0] - 1) * 100, color=COLORS[name], ls=STYLES[name],
                        label=LABELS[name])
            ax.set_title(f"{coin}, {PERIOD_LABELS[period]}", loc="left", color=INK)
            ax.tick_params(axis="x", labelsize=7)
            for lab in ax.get_xticklabels():
                lab.set_rotation(0)
            ax.xaxis.set_major_locator(matplotlib.dates.MonthLocator(bymonth=(1, 7)))
            ax.xaxis.set_major_formatter(matplotlib.dates.DateFormatter("%m.%y"))
            if j == 0:
                ax.set_ylabel("доходность, %")
    handles, labels = axes[0, 0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", ncol=4, bbox_to_anchor=(0.5, 1.04))
    fig.tight_layout()
    save(fig, "equity")


def gate_signal(data: pd.DataFrame, alpha: float, window: int, weight: float = 1.0) -> pd.Series:
    """g_t по funding строго до t (окно сдвинуто на час), годовых."""
    f_bar = data["funding_rate"].rolling(window).mean().shift(1) * HOURS_PER_YEAR
    r = (1 + data["aave_rate"]) ** HOURS_PER_YEAR - 1
    return (1 - alpha) * f_bar - weight * r


def funding_vs_aave(runs: dict, gate: dict) -> None:
    fig, axes = plt.subplots(2, 1, figsize=(6.6, 2.35), sharex=True)
    for ax, coin in zip(axes, COINS):
        data = load_hourly(coin)
        alpha = 1 / (1 + load_calibration(coin).target_leverage)
        window = gate["GATE_WINDOW_HOURS"]
        carry = (1 - alpha) * data["funding_rate"].rolling(window).mean().shift(1) * HOURS_PER_YEAR
        span = (data.index >= IS_START) & (data.index < OOS_END)
        ax.plot(data.index[span], carry[span] * 100, color=COLORS["basis"],
                label=f"(1−α*)·funding, ср. за {window // 24} дн.")
        ax.plot(data.index[span], data.loc[span, "aave_apy"] * 100, color=COLORS["aave"], ls=":",
                lw=1.6, label="APY Aave USDC")
        ax.axhline(0, color=MUTED, lw=0.7)
        for period in PERIODS:
            out = runs[coin, period, "gated"]["SPOT_amount"] <= 0
            blocks = (out != out.shift()).cumsum()
            for _, seg in out[out].groupby(blocks[out]):
                ax.axvspan(seg.index[0], seg.index[-1], color=COLORS["gated"], alpha=0.3, lw=0)
        ax.axvline(OOS_START, color=INK, lw=0.8, ls="--")
        ax.text(OOS_START, ax.get_ylim()[1], " проверка →", va="top", fontsize=7, color=INK)
        ax.set_title(coin, loc="left", color=INK)
        ax.set_ylabel("% годовых")
    axes[0].fill_between([], [], color=COLORS["gated"], alpha=0.3, label="подобранный гейт вне позиции")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.tight_layout()
    fig.legend(handles, labels, loc="lower center", ncol=3, bbox_to_anchor=(0.5, 0.98))
    save(fig, "funding_vs_aave")


TRIGGERS = {"aave": (1.0, "carry ниже Aave"), "funding<0": (0.0, "funding < 0 (триггер гейта)")}
TRIGGER_COLORS = {"aave": "#2a78d6", "funding<0": "#eb6834"}


def low_funding_episodes(gate: dict) -> pd.DataFrame:
    rows = []
    for coin in COINS:
        data = load_hourly(coin)
        alpha = 1 / (1 + load_calibration(coin).target_leverage)
        span = (data.index >= IS_START) & (data.index < OOS_END)
        r = (1 + data["aave_rate"]) ** HOURS_PER_YEAR - 1
        adv = r - (1 - alpha) * data["funding_rate"] * HOURS_PER_YEAR
        for trigger, (weight, _) in TRIGGERS.items():
            g = gate_signal(data, alpha, gate["GATE_WINDOW_HOURS"], weight)
            low = (g < 0) & span
            blocks = (low != low.shift()).cumsum()
            for _, seg in low[low].groupby(blocks[low]):
                t0, t1 = seg.index[0], seg.index[-1]
                days = len(seg) / 24
                mean_adv = float(adv.loc[t0:t1].mean())
                rows.append({"coin": coin, "trigger": trigger, "period": "IS" if t0 < IS_END else "OOS",
                             "start": t0, "days": days, "aave_advantage": mean_adv,
                             "exit_gain": mean_adv * days / 365, "cycle_cost": cycle_cost(alpha)})
    ep = pd.DataFrame(rows)
    ep["pays_off"] = ep["exit_gain"] > ep["cycle_cost"]
    ep.to_csv(ROOT / "results" / "low_funding_episodes.csv", index=False)
    return ep


def episodes_plot(ep: pd.DataFrame) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(6.6, 2.15), sharey=True)
    t = np.logspace(np.log10(0.04), np.log10(400), 200)
    for ax, coin in zip(axes, COINS):
        sub = ep[ep.coin == coin]
        cost = sub["cycle_cost"].iloc[0]
        counts = []
        for trigger, (_, label) in TRIGGERS.items():
            s = sub[sub.trigger == trigger]
            ax.scatter(s["days"], s["aave_advantage"] * 100, s=14, color=TRIGGER_COLORS[trigger],
                       marker="o" if trigger == "aave" else "^", edgecolor="white", linewidth=0.5,
                       label=label, zorder=3)
            counts.append(f"{len(s)}/{int(s.pays_off.sum())}")
        ax.plot(t, cost / (t / 365) * 100, color=INK, lw=1.0, label=f"окупаемость цикла, C={cost * 100:.2f}%")
        ax.set_xscale("log")
        ax.set_ylim(-30, 60)
        ax.axhline(0, color=MUTED, lw=0.7)
        ax.set_title(f"{coin}: эпизодов/окупилось бы {counts[0]} и {counts[1]}", loc="left", color=INK)
        ax.set_xlabel("длительность эпизода, дни (лог.)")
    axes[0].set_ylabel("преимущество Aave над carry,\n% годовых (ex post)")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.tight_layout()
    fig.legend(handles, labels, loc="lower center", ncol=3, bbox_to_anchor=(0.5, 0.97), fontsize=7)
    save(fig, "episodes")


def sensitivity_plot() -> None:
    sens = pd.read_csv(ROOT / "results" / "sensitivity_costs.csv")
    fig, axes = plt.subplots(1, 4, figsize=(6.6, 1.65), sharey=True)
    for ax, (coin, period) in zip(axes, [(c, p) for c in COINS for p in PERIODS]):
        s = sens[(sens.coin == coin) & (sens.period == period)]
        x = np.arange(3)
        for k, name in enumerate(("basis", "gated")):
            v = s[s.strategy == name].sort_values("cost_multiplier")["cagr"].values * 100
            ax.bar(x + (k - 0.5) * 0.38, v, width=0.36, color=COLORS[name], label=LABELS[name])
        ax.set_xticks(x, ["×0.5", "×1", "×2"])
        ax.set_title(f"{coin}, {PERIOD_LABELS[period]}", loc="left", color=INK)
        ax.grid(axis="x", visible=False)
    axes[0].set_ylabel("CAGR, %")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", ncol=2, bbox_to_anchor=(0.5, 1.08))
    fig.tight_layout()
    save(fig, "sensitivity")


def main() -> None:
    gate = json.loads((ROOT / "results" / "gate_params.json").read_text())
    runs = {}
    for coin in COINS:
        cal, data = load_calibration(coin), load_hourly(coin)
        for period, (start, end) in PERIODS.items():
            for name in STRATEGY_NAMES:
                runs[coin, period, name] = run(name, coin, cal, start, end, data=data,
                                               gate=gate if name == "gated" else None)[2]
    equity_curves(runs)
    funding_vs_aave(runs, gate)
    ep = low_funding_episodes(gate)
    episodes_plot(ep)
    sensitivity_plot()
    print(ep.groupby(["coin", "period"]).agg(n=("days", "size"), median_days=("days", "median"),
                                             pays=("pays_off", "sum")).to_string())


if __name__ == "__main__":
    main()
