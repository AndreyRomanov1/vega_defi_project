"""Шаг 1 конвейера: загрузка рядов и сборка data/processed."""
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd  # noqa: E402

from basisgate.config import COINS, DATA_END, DATA_START, PROCESSED_DIR  # noqa: E402
from basisgate.data import (  # noqa: E402
    aave_hourly_rate, hl_price_divergence, load_aave_daily, load_funding, load_spot_price,
)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    manifest = {
        "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "period": f"{DATA_START:%Y-%m-%d} .. {DATA_END:%Y-%m-%d} (правая граница не включена)",
        "files": {},
    }

    daily = load_aave_daily()
    daily_path = PROCESSED_DIR / "aave_usdc_arbitrum_daily.csv"
    daily.loc[:DATA_END].to_csv(daily_path, index_label="date")
    aave_rate, aave_apy, aave_meta = aave_hourly_rate(daily)
    manifest["aave"] = aave_meta

    for coin in COINS:
        price, high, price_meta = load_spot_price(coin)
        funding, funding_meta = load_funding(coin)
        df = pd.DataFrame({
            "price": price,
            "funding_rate": funding,
            "aave_rate": aave_rate,
            "aave_apy": aave_apy,
            "high": high,
        })
        df.index.name = "timestamp"
        if df.isna().any().any():
            raise ValueError(f"{coin}: пропуски после очистки\n{df.isna().sum()}")
        path = PROCESSED_DIR / f"{coin}_1h.csv"
        df.to_csv(path)
        manifest[coin] = {
            "price": price_meta,
            "funding": funding_meta,
            "rows": len(df),
            "hl_4h_vs_binance_spot": hl_price_divergence(coin, price),
        }
        print(coin, json.dumps(manifest[coin], ensure_ascii=False))

    for path in sorted(PROCESSED_DIR.glob("*.csv")):
        manifest["files"][path.name] = sha256(path)
    (PROCESSED_DIR / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    print("aave", json.dumps(aave_meta, ensure_ascii=False))


if __name__ == "__main__":
    main()
