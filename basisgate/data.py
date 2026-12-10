"""Загрузка и очистка рядов: funding Hyperliquid, цены Binance spot, APY Aave.

Сырые ответы кэшируются в data/raw (загрузчики fractal пишут туда через
DATA_PATH), очищенные часовые ряды сохраняются в data/processed.
"""
import json
import os
from datetime import datetime

import numpy as np
import pandas as pd
import requests

from basisgate.config import (
    AAVE_POOL_ID, BINANCE_SYMBOLS, DATA_END, DATA_START, HOURS_PER_YEAR, IS_START, RAW_DIR,
)

# Загрузчики fractal берут каталог кэша из DATA_PATH в момент создания
os.environ.setdefault("DATA_PATH", str(RAW_DIR))

from fractal.loaders.binance import BinanceKlinesLoader  # noqa: E402
from fractal.loaders.binance.binance_client import SPOT_SECTION  # noqa: E402
from fractal.loaders.hyperliquid import (  # noqa: E402
    HyperliquidFundingRatesLoader, HyperliquidPerpsPricesLoader,
)


class BinanceSpotKlinesLoader(BinanceKlinesLoader):
    """OHLCV спота Binance.

    ``BinanceSpotPriceLoader`` возвращает close бара с меткой его открытия,
    что сдвигает цену на бар вперёд; здесь берём полный OHLCV и используем open.
    """
    _SECTION = SPOT_SECTION
    _KLINES_ENDPOINT = "/api/v3/klines"


def hourly_index(start: datetime = DATA_START, end: datetime = DATA_END) -> pd.DatetimeIndex:
    return pd.date_range(start, end, freq="1h", inclusive="left", tz="UTC")


def load_spot_price(coin: str) -> tuple[pd.Series, pd.Series, dict]:
    """Цена open и максимум high часового бара Binance spot на сетке часов.

    open — цена исполнения и проверки ликвидации в бэктесте; high нужен только
    для оценки внутричасовых пересечений барьера ликвидации.
    """
    klines = BinanceSpotKlinesLoader(
        BINANCE_SYMBOLS[coin], interval="1h", start_time=DATA_START, end_time=DATA_END,
    ).read(with_run=True)
    price = klines["open"].astype(float)
    idx = hourly_index()
    missing = int((~idx.isin(price.index)).sum())
    price = price.reindex(idx).ffill()
    high = klines["high"].astype(float).reindex(idx).fillna(price)
    return price, high, {"source": "Binance spot /api/v3/klines 1h, open (+ high)", "missing_hours_ffilled": missing}


def load_funding(coin: str) -> tuple[pd.Series, dict]:
    """Часовой funding Hyperliquid (доля за час; > 0 — лонги платят шортам)."""
    funding = HyperliquidFundingRatesLoader(coin, start_time=DATA_START, end_time=DATA_END).read(with_run=True)
    rate = funding["rate"].astype(float)
    # метки приходят с миллисекундным дрожанием — приводим к часу
    rate.index = rate.index.floor("h")
    rate = rate.groupby(level=0).last()
    idx = hourly_index()
    missing = int((~idx.isin(rate.index)).sum())
    # пропущенный час считаем часом без платежа
    rate = rate.reindex(idx).fillna(0.0)
    return rate, {"source": "Hyperliquid /info fundingHistory", "missing_hours_zero_filled": missing}


def load_aave_daily() -> pd.DataFrame:
    """Дневной APY Aave V3 USDC (Arbitrum) из бесплатного DefiLlama Yields.

    Загрузчик fractal ``DefiLlamaYieldsLoader`` требует Pro-ключ, а
    ``AaveV3ArbitrumLoader`` отдаёт только последний год, поэтому
    используем открытый эндпоинт ``yields.llama.fi/chart/{pool}``.
    """
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    resp = requests.get(f"https://yields.llama.fi/chart/{AAVE_POOL_ID}", timeout=60)
    resp.raise_for_status()
    payload = resp.json()
    (RAW_DIR / f"defillama_chart_{AAVE_POOL_ID}.json").write_text(json.dumps(payload))
    df = pd.DataFrame(payload["data"])
    df["date"] = pd.to_datetime(df["timestamp"], utc=True).dt.floor("D")
    # apy в процентах; apyBase — запасной вариант, если apy пуст
    df["apy"] = df["apy"].fillna(df["apyBase"]) / 100.0
    return df.groupby("date")[["apy", "tvlUsd"]].last()


def aave_hourly_rate(daily: pd.DataFrame) -> tuple[pd.Series, pd.Series, dict]:
    """Перевод дневного APY в ставку за час.

    Снимок за день D применяется к часам дня D+1: так стратегия не видит
    ставку раньше, чем она опубликована.
    """
    days = pd.date_range(DATA_START, DATA_END, freq="D", inclusive="left", tz="UTC")
    apy = daily["apy"].shift(1, freq="D")
    missing = int((~days.isin(apy.index)).sum())
    apy = apy.reindex(days.union(apy.index)).ffill().reindex(days)
    # история пула начинается 2023-06-28: дни прогрева до неё заполняем
    # первым значением; на период оценки (с IS_START) это не влияет
    head_missing = int(apy.isna().sum())
    if head_missing and apy.first_valid_index() > IS_START:
        raise ValueError(f"нет APY Aave на начало периода подбора: первый день {apy.first_valid_index()}")
    apy = apy.bfill()
    apy_h = apy.reindex(hourly_index(), method="ffill")
    rate_h = (1.0 + apy_h) ** (1.0 / HOURS_PER_YEAR) - 1.0
    return rate_h, apy_h, {
        "source": f"DefiLlama yields.llama.fi/chart/{AAVE_POOL_ID} (Aave V3 USDC, Arbitrum), daily APY",
        "missing_days_filled": missing,
        "warmup_days_backfilled": head_missing,
        "lag": "APY за день D применяется к часам дня D+1",
    }


def hl_price_divergence(coin: str, spot: pd.Series) -> dict:
    """Расхождение open 4h-свечей perp Hyperliquid и open Binance spot на пересечении."""
    hl = HyperliquidPerpsPricesLoader(coin, interval="4h", start_time=DATA_START, end_time=DATA_END).read(with_run=True)
    hl = hl["price"].astype(float)
    common = hl.index.intersection(spot.index)
    diff_bps = (np.log(hl.loc[common] / spot.loc[common]) * 1e4).abs()
    return {
        "window": f"{common.min():%Y-%m-%d} .. {common.max():%Y-%m-%d}",
        "n_bars": int(len(common)),
        "median_abs_bps": round(float(diff_bps.median()), 2),
        "mean_abs_bps": round(float(diff_bps.mean()), 2),
        "p99_abs_bps": round(float(diff_bps.quantile(0.99)), 2),
    }
