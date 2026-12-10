PY := .venv/bin/python
# движок LaTeX: pdfLaTeX через latexmk (пакеты TeX Live — см. README)
LATEXCMD ?= latexmk -pdf -interaction=nonstopmode -halt-on-error

.PHONY: setup data calibrate tune compare slide24 sensitivity robustness figures report-inputs report test all

setup:
	uv venv --python 3.12 .venv
	uv pip install --python $(PY) -r requirements.txt

# скачать сырые ряды в data/raw и собрать data/processed
data:
	$(PY) scripts/01_build_data.py

# α*, α_L, α_U по периоду подбора -> results/calibration.json
calibrate:
	$(PY) scripts/02_calibrate.py

# подбор гейта только на периоде подбора: коридор с α_U (основной) и без него (доп. анализ)
tune:
	$(PY) scripts/05_tune_gate.py upper
	$(PY) scripts/05_tune_gate.py noupper

# четыре стратегии на периодах подбора и проверки -> results/comparison_*.csv
compare:
	$(PY) scripts/03_compare.py

# сверка исходного basis с basis_pitch, слайд 24 -> results/slide24_check.json
slide24:
	$(PY) scripts/04_slide24.py

# издержки ×0.5/×1/×2 для basis и гейта -> results/sensitivity_costs.csv
sensitivity:
	$(PY) scripts/06_sensitivity.py

# пересечения барьера ликвидации по high и бутстрэп разницы гейт − basis -> results/robustness.json
robustness:
	$(PY) scripts/09_robustness.py

# графики report/figures/*.pdf и results/low_funding_episodes.csv
figures:
	$(PY) scripts/07_figures.py

# числа и таблицы для отчёта из results/ -> report/generated
report-inputs:
	$(PY) scripts/08_report_inputs.py

report: report-inputs
	cd report && $(LATEXCMD) main.tex

all: calibrate tune compare slide24 sensitivity robustness figures report-inputs

test:
	$(PY) -m pytest -q -p no:cacheprovider
