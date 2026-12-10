# Spot–perp basis на Hyperliquid с funding-гейтом

Итоговый проект курса по DeFi: исследование и бэктест стратегии spot–perp basis
по BTC и ETH на Hyperliquid на библиотеке
[fractal-defi](https://github.com/Logarithm-Labs/fractal-defi).

- **Бейзлайн** — basis из работы Krestenko et al. (слайды `basis_pitch`): доля маржи α
  подбирается по вероятности ликвидации, ребаланс при выходе α из коридора [α_L, α_U].
- **Гипотеза улучшения** — funding-гейт: когда скользящий funding (только по прошлым
  часам) падает ниже порога, позиция закрывается и капитал уходит в USDC на Aave;
  возврат — с гистерезисом. Выход из базиса дороже входа (38,9 против 19 б.п.).
- **Сравнение** с исходным basis, статичным плечом без ребалансировки и депозитом
  USDC в Aave. Параметры гейта подобраны на 07.2023–06.2025 и один раз проверены
  на 07.2025–11.2026.

**Итог: гипотеза не подтвердилась.** Вне выборки гейт уступает исходному basis по
обоим активам: эпизоды низкого funding слишком короткие, чтобы окупить цикл выхода
и входа. Подробности — в отчёте `report/main.pdf`.

## Воспроизведение

Нужны Python 3.12, [uv](https://github.com/astral-sh/uv) и, для PDF,
[tectonic](https://tectonic-typesetting.github.io) или XeLaTeX/pdfLaTeX.

```bash
make setup    # .venv и зависимости; fractal-defi с фиксированного коммита
make all      # калибровка, подбор гейта, сравнение, сверка со слайдом 24,
              # чувствительность, графики, числа для отчёта
make test     # тесты
make report   # report/main.pdf (по умолчанию tectonic; TEX="latexmk -xelatex" — иначе)
```

Очищенные ряды лежат в `data/processed/`, поэтому `make all` не ходит в сеть.
`make data` заново скачивает исходные данные (Hyperliquid, Binance, DefiLlama) и
пересобирает `data/processed/`. Сверка цен с Hyperliquid в манифесте зависит от
даты загрузки: API отдаёт только последние 5000 свечей.

| Цель | Скрипт | Результат |
|---|---|---|
| `data` | `scripts/01_build_data.py` | `data/processed/*.csv`, `manifest.json` |
| `calibrate` | `scripts/02_calibrate.py` | `results/calibration.json` |
| `tune` | `scripts/05_tune_gate.py` | `results/gate_grid.csv`, `gate_params.json`, `gate_selection.json` |
| `compare` | `scripts/03_compare.py` | `results/comparison_default.csv`, `comparison_tuned.csv` |
| `slide24` | `scripts/04_slide24.py` | `results/slide24_check.json` |
| `sensitivity` | `scripts/06_sensitivity.py` | `results/sensitivity_costs.csv` |
| `figures` | `scripts/07_figures.py` | `report/figures/*`, `results/low_funding_episodes.csv` |
| `report-inputs` | `scripts/08_report_inputs.py` | `report/generated/*.tex` |

Подбор гейта (`tune`) использует только период подбора. Параметры выбраны и
закоммичены до единственного прогона на проверке — это видно по истории git.

## Структура

```
basisgate/          код проекта
  config.py         периоды, активы, источники
  data.py           загрузка и очистка рядов (загрузчики fractal + DefiLlama)
  calibration.py    Π_liq, α*, α_L, α_U
  strategies.py     стратегии и сущности на fractal-defi
  backtest.py       наблюдения, прогон, метрики
scripts/            шаги конвейера по порядку
tests/              тесты: Π_liq против Монте-Карло, отсутствие подглядывания,
                    сохранение капитала, целостность данных и отчёта
data/processed/     очищенные часовые ряды + манифест с sha256
results/            все численные результаты
report/             отчёт: main.tex, generated/ (числа из results/), figures/
```

Все числа в отчёте подставляются макросами из `report/generated/numbers.tex`,
который строится по `results/`. Тест `tests/test_report.py` проверяет, что
каждое число в тексте определено.

## Данные

Только бесплатные источники без ключей:

- funding Hyperliquid (`/info fundingHistory`), часовой с 2023-06-08;
- open часовых свечей Binance spot (BTCUSDT, ETHUSDT) как цена обеих ног;
- дневной APY Aave V3 USDC на Arbitrum из DefiLlama (`yields.llama.fi`).

## Прозрачность

Код и отчёт написаны с помощью LLM (Claude), полный чат приложен к сдаче.
