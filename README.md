# Spot–perp basis на Hyperliquid с funding-гейтом

Итоговый проект курса по DeFi: исследование и бэктест стратегии spot–perp basis
по BTC и ETH на Hyperliquid на библиотеке
[fractal-defi](https://github.com/Logarithm-Labs/fractal-defi).

**Отчёт (whitepaper, 5 страниц): [`report/main.pdf`](report/main.pdf).**

## О проекте

Стратегия держит длинный спот и равный по размеру шорт бессрочного фьючерса (perp)
на Hyperliquid и зарабатывает на funding, оставаясь дельта-нейтральной.

- **Бейзлайн** — basis по операционному рецепту Krestenko et al. (слайды `basis_pitch`
  курса, слайд 27): доля маржи α* подбирается по вероятности ликвидации, при выходе α
  из коридора [α_L, α_U] позиция ребалансируется к α*.
- **Гипотеза улучшения** — funding-гейт: когда скользящий funding (только по прошлым
  часам) падает ниже порога, позиция закрывается и капитал уходит в USDC на Aave;
  возврат — с гистерезисом. Выход из базиса дороже входа (38,9 против 19 б.п.).
- **Сравнение** с бейзлайном, статичным плечом без ребалансировки и депозитом USDC
  в Aave. Параметры гейта подобраны на 07.2023–06.2025 и один раз проверены на
  07.2025–11.2026.

**Итог: гипотеза не подтверждается.** Вне выборки гейт уступает бейзлайну (CAGR 6,0%
против 6,2% для BTC, 4,6% против 5,5% для ETH); по блочному бутстрэпу для BTC разница
неотличима от нуля, для ETH гейт значимо хуже. Эпизоды низкого funding почти всегда
короче, чем нужно для окупаемости цикла выхода и входа. На коридоре без α_U гейт
обгоняет basis, но за счёт сброса доли маржи к α*, а не выбора момента.

Все численные результаты лежат в `results/`, графики — в `report/figures/`.
Слайды курса, на которые ссылается отчёт, в репозиторий не входят.

## Воспроизведение

Нужны Python 3.12 и [uv](https://github.com/astral-sh/uv); для сборки PDF — pdfLaTeX
с latexmk. Без LaTeX воспроизводятся все результаты, кроме самого PDF.

```bash
make setup    # .venv и зависимости; fractal-defi с фиксированного коммита
make all      # калибровка, подбор гейта, сравнение, сверка со слайдом 24,
              # чувствительность, проверки устойчивости, графики, числа для отчёта
make test     # тесты
make report   # report/main.pdf через latexmk -pdf (другой движок: LATEXCMD="...")
```

`make all` работает на закоммиченных данных из `data/processed/` и в сеть не ходит;
полный прогон занимает несколько минут. `make data` заново скачивает исходные ряды
(Hyperliquid, Binance, DefiLlama) и пересобирает `data/processed/`. Сверка цен с
Hyperliquid в манифесте зависит от даты загрузки: API отдаёт только последние 5000 свечей.

Пакеты TeX Live: на Arch — `texlive-basic texlive-latex texlive-latexrecommended
texlive-latexextra texlive-fontsrecommended texlive-langcyrillic texlive-binextra`;
на Debian/Ubuntu — `texlive-latex-base texlive-latex-recommended texlive-latex-extra
texlive-fonts-recommended cm-super texlive-lang-cyrillic latexmk`.

| Цель | Скрипт | Результат |
|---|---|---|
| `data` | `scripts/01_build_data.py` | `data/processed/*.csv`, `manifest.json` |
| `calibrate` | `scripts/02_calibrate.py` | `results/calibration.json` |
| `tune` | `scripts/05_tune_gate.py` | `results/gate_grid*.csv`, `gate_params*.json`, `gate_selection*.json` |
| `compare` | `scripts/03_compare.py` | `results/comparison_default.csv`, `comparison_tuned.csv` |
| `slide24` | `scripts/04_slide24.py` | `results/slide24_check.json` |
| `sensitivity` | `scripts/06_sensitivity.py` | `results/sensitivity_costs.csv` |
| `robustness` | `scripts/09_robustness.py` | `results/robustness.json` (ликвидация по high, бутстрэп) |
| `figures` | `scripts/07_figures.py` | `report/figures/*`, `results/low_funding_episodes.csv` |
| `report-inputs` | `scripts/08_report_inputs.py` | `report/generated/*.tex` |

Подбор гейта (`tune`) использует только период подбора. Для основного коридора параметры
выбраны и закоммичены до единственного прогона на проверке (коммиты `48bc903`, `1a28c60`);
повторный запуск воспроизводит их побайтно. Подбор для коридора без α_U сделан позже,
при известных результатах проверки, — это дополнительный анализ.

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
report/             отчёт: main.pdf, main.tex, generated/ (числа из results/), figures/
llm/                транскрипт сессии работы с LLM
```

Все числа в отчёте подставляются макросами из `report/generated/numbers.tex`,
который строится по `results/`. Тест `tests/test_report.py` проверяет, что
каждое число в тексте определено.

## Данные

Только бесплатные источники без ключей:

- funding Hyperliquid (`/info fundingHistory`), часовой с 2023-06-08;
- open и high часовых свечей Binance spot (BTCUSDT, ETHUSDT); open — цена обеих ног,
  high — только для проверки ликвидации внутри часа;
- дневной APY Aave V3 USDC на Arbitrum из DefiLlama (`yields.llama.fi`).

## Использование LLM

Проект выполнен в одной сессии [Claude Code](https://claude.com/claude-code) (модель Claude).
LLM разбирала код fractal-defi, писала конвейер данных, стратегии, тесты, графики и
текст отчёта в LaTeX, запускала расчёты и проверяла результаты. Автор ставил задачу,
выбирал стратегию, гипотезу и разбиение периодов, принимал решения по спорным
допущениям и проверял отчёт по слайдам курса. Так, ошибку в выборе бейзлайна
(прочтение слайда 27) нашёл автор, после чего бейзлайн был исправлен.

Корректность вычислений проверяется не доверием к LLM, а тестами (`make test`) и
генерацией всех чисел отчёта из `results/`. Полный транскрипт сессии лежит в
[`llm/`](llm/).
