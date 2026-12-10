"""Общие константы проекта: периоды, активы, источники данных."""
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
PROCESSED_DIR = ROOT / "data" / "processed"

COINS = ("BTC", "ETH")
BINANCE_SYMBOLS = {"BTC": "BTCUSDT", "ETH": "ETHUSDT"}

# Aave V3 USDC (нативный) на Arbitrum в DefiLlama Yields
AAVE_POOL_ID = "d9fa8e14-0447-4207-9ae8-7810199dfa1f"

UTC = timezone.utc
# Начало данных: с 2023-06-08 funding Hyperliquid часовой (до этого шаг 8 ч).
# Отрезок до 2023-07-01 служит прогревом скользящих окон.
DATA_START = datetime(2023, 6, 8, tzinfo=UTC)
DATA_END = datetime(2026, 12, 1, tzinfo=UTC)  # не включительно

# Подбор параметров (in-sample) и проверка вне выборки (out-of-sample)
IS_START = datetime(2023, 7, 1, tzinfo=UTC)
IS_END = datetime(2025, 7, 1, tzinfo=UTC)
OOS_START = IS_END
OOS_END = DATA_END

HOURS_PER_YEAR = 365 * 24
