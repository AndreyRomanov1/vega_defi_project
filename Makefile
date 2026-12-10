PY := .venv/bin/python

.PHONY: setup data calibrate compare test all

setup:
	uv venv --python 3.12 .venv
	uv pip install --python $(PY) -r requirements.txt

# скачать сырые ряды в data/raw и собрать data/processed
data:
	$(PY) scripts/01_build_data.py

# α*, α_L, α_U по периоду подбора -> results/calibration.json
calibrate:
	$(PY) scripts/02_calibrate.py

# четыре стратегии на периодах подбора и проверки -> results/comparison_*.csv
compare:
	$(PY) scripts/03_compare.py

all: calibrate compare

test:
	$(PY) -m pytest -q -p no:cacheprovider
