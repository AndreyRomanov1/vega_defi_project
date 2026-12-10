PY := .venv/bin/python

.PHONY: setup data

setup:
	uv venv --python 3.12 .venv
	uv pip install --python $(PY) -r requirements.txt

# скачать сырые ряды в data/raw и собрать data/processed
data:
	$(PY) scripts/01_build_data.py
