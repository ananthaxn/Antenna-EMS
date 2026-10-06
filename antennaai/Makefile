# Antenna Studio - the only work interface.
# Every entry point goes through make. Do not hand-invoke openEMS.exe.

PY := .venv/Scripts/python.exe
WHEELS := ../tools/openEMS/python

.PHONY: install preflight selftest test test-full test-ci run agent knowledge gui app webdev clean help

help:
	@echo "make install    - create .venv (Python 3.11), install package + openEMS wheels"
	@echo "make preflight  - check solver, venv, dirs, model backend (no FDTD)"
	@echo "make selftest   - one fast 2.45 GHz dipole FDTD end-to-end (~30 s)"
	@echo "make test       - fast pytest suite"
	@echo "make test-full  - include slow FDTD tests"
	@echo "make test-ci    - full suite; exit 0 only when failures equal tests/known_failures.txt"
	@echo "make run TYPE=patch FREQ_GHZ=10.5 [FULL=1] [EXTRA=\"h=1.575\"]"
	@echo "make agent PROMPT=\"design a patch at 10.5 GHz on RT5880\" [ITERS=4] [FAST=1]"
	@echo "make web        - build web client once, serve http://127.0.0.1:8738, open browser"
	@echo "make webdev     - vite dev server on 3091 proxying to the backend"
	@echo "make gui        - desktop window (pywebview)"
	@echo "make knowledge  - print the curated knowledge context"
	@echo "make clean      - purge raw FDTD scratch only; published runs and designs are kept"

.venv:
	py -3.11 -m venv .venv
	$(PY) -m pip install --upgrade pip

install: .venv
	$(PY) -m pip install -e ".[dev]"
	$(PY) -m pip install --no-index --find-links "$(WHEELS)" CSXCAD openEMS
	$(PY) -m antennaai.cli preflight

preflight:
	$(PY) -m antennaai.cli preflight

selftest:
	$(PY) -m antennaai.cli selftest

test:
	$(PY) -m pytest tests

test-full:
	$(PY) -m pytest tests -m ""

test-ci:
	$(PY) -m pytest tests -q --tb=no > pytest.log || true
	$(PY) tools/check_failures.py pytest.log tests/known_failures.txt

run:
	$(PY) -m antennaai.cli run --type $(TYPE) --freq-ghz $(FREQ_GHZ) $(if $(FULL),--full,) $(if $(EXTRA),--extra "$(EXTRA)",)

agent:
	$(PY) -m antennaai.cli agent --prompt "$(PROMPT)" $(if $(ITERS),--iterations $(ITERS),) $(if $(FAST),--fast,) $(if $(MODEL),--model $(MODEL),)

knowledge:
	$(PY) -m antennaai.cli knowledge

gui:
	$(PY) -m antennaai.cli gui

app:
	$(PY) -m antennaai.cli app --browser

web:
	$(PY) tools/webdev.py

webdev:
	$(PY) tools/webdev.py --dev

clean:
	$(PY) -m antennaai.cli clean
