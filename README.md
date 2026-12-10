# Spot–perp basis на Hyperliquid с funding-гейтом

Итоговый проект курса по DeFi. Бэктест на библиотеке
[fractal-defi](https://github.com/Logarithm-Labs/fractal-defi) стратегии spot–perp basis
по BTC и ETH на Hyperliquid: базовая стратегия с коридором по доле маржи α
(по слайдам basis_pitch) и её модификация с funding-гейтом — выход в USDC на Aave,
когда скользящий funding падает ниже порога, с гистерезисом и асимметричными
издержками выхода/входа.

## Воспроизведение

Нужны Python 3.12 и [uv](https://github.com/astral-sh/uv).

```bash
make setup   # окружение .venv, fractal-defi с фиксированного коммита
make data    # загрузка рядов и сборка data/processed
```

## Структура

- `basisgate/` — код проекта (данные, калибровка, стратегии);
- `scripts/` — шаги конвейера по порядку;
- `data/processed/` — очищенные часовые ряды, которые используются в бэктесте;
- `report/` — отчёт в LaTeX.

## Данные

Только бесплатные источники без ключей: funding Hyperliquid (`/info`),
часовые свечи Binance spot, APY Aave V3 USDC на Arbitrum из DefiLlama
(`yields.llama.fi`). Подробности — в `data/processed/manifest.json` и в отчёте.
