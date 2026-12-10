"""Шаг 2 конвейера: калибровка α*, α_L, α_U по периоду подбора."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from basisgate.backtest import load_hourly  # noqa: E402
from basisgate.calibration import (  # noqa: E402
    EPS_STATIC, H_STATIC_DAYS, VOL_STRESS, annual_vol, calibrate, min_alpha,
)
from basisgate.config import COINS, IS_END, IS_START, ROOT  # noqa: E402

# α* со слайда 17 basis_pitch (Hyperliquid) для сверки
SLIDE_ALPHA_HL = {"BTC": 0.127, "ETH": 0.176}


def sigma_for_alpha(theta_f: float, alpha: float) -> float:
    """σ (без стресса), при которой α* совпадает с заданным — для сверки со слайдом 17."""
    lo, hi = 0.05, 3.0
    for _ in range(100):
        mid = 0.5 * (lo + hi)
        if min_alpha(theta_f, VOL_STRESS * mid, H_STATIC_DAYS / 365.0, EPS_STATIC) < alpha:
            lo = mid
        else:
            hi = mid
    return hi


def main() -> None:
    out = {}
    for coin in COINS:
        d = load_hourly(coin)
        d = d.loc[(d.index >= IS_START) & (d.index < IS_END)]
        cal = calibrate(coin, d["price"], d["funding_rate"])
        # окно слайда 17: последние 180 дней периода подбора
        sigma_180 = annual_vol(d["price"].iloc[-180 * 24:])
        out[coin] = cal.to_dict() | {
            "alpha_star_slide17": SLIDE_ALPHA_HL[coin],
            "sigma_180d": sigma_180,
            "alpha_star_180d": min_alpha(cal.theta, VOL_STRESS * sigma_180, H_STATIC_DAYS / 365.0, EPS_STATIC),
            "sigma_implied_by_slide17": sigma_for_alpha(cal.theta, SLIDE_ALPHA_HL[coin]),
        }
        print(coin, {k: round(v, 4) if isinstance(v, float) else v for k, v in out[coin].items()})
    path = ROOT / "results" / "calibration.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
