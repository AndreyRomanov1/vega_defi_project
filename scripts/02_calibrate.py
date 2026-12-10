"""Шаг 2 конвейера: калибровка α*, α_L, α_U по периоду подбора."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from basisgate.backtest import load_hourly  # noqa: E402
from basisgate.calibration import calibrate  # noqa: E402
from basisgate.config import COINS, IS_END, IS_START, ROOT  # noqa: E402

# α* со слайда 17 basis_pitch (Hyperliquid) для сверки
SLIDE_ALPHA_HL = {"BTC": 0.127, "ETH": 0.176}


def main() -> None:
    out = {}
    for coin in COINS:
        d = load_hourly(coin)
        d = d.loc[(d.index >= IS_START) & (d.index < IS_END)]
        cal = calibrate(coin, d["price"], d["funding_rate"])
        out[coin] = cal.to_dict() | {"alpha_star_slide17": SLIDE_ALPHA_HL[coin]}
        print(coin, {k: round(v, 4) if isinstance(v, float) else v for k, v in out[coin].items()})
    path = ROOT / "results" / "calibration.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
