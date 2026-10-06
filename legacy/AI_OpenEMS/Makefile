# The agent's only interface. Do not invoke openEMS or python -m antennaai from a prompt.
# GNU Make 4.x on Windows uses cmd.exe for recipes.

ifeq ($(OS),Windows_NT)
  PYTHON := .venv/Scripts/python.exe
else
  PYTHON := .venv/bin/python
endif

.PHONY: preflight test test-full selftest run agent knowledge gui install clean

preflight:
	$(PYTHON) -m antennaai.cli preflight

test:
	$(PYTHON) -m pytest tests

test-full:
	$(PYTHON) -m pytest tests -m slow

selftest:
	$(PYTHON) -m antennaai.cli selftest

# Usage: make run TYPE=patch FREQ=2.4 [FULL=1] EXTRA="sub_er=2.2 sub_h=1.575"
# Default is fast mode (predictable runtime); FULL=1 runs production accuracy.
run:
	$(PYTHON) -m antennaai.cli run --type $(TYPE) $(if $(FREQ),--freq $(FREQ),) $(if $(FULL),,--fast) $(foreach e,$(EXTRA),--set $(e))

# Usage: make agent PROMPT="Design a patch at 10.5 GHz on RT5880, S11 <= -15 dB" [ITERS=4] [MODEL=qwen3:8b] [FAST=1]
agent:
	$(PYTHON) -m antennaai.cli agent "$(PROMPT)" $(if $(ITERS),--iters $(ITERS),) $(if $(MODEL),--model $(MODEL),) $(if $(FAST),--fast,)

knowledge:
	$(PYTHON) -m antennaai.cli knowledge

gui:
	$(PYTHON) -m antennaai.cli gui

install:
	$(PYTHON) -m pip install -e .
	$(PYTHON) -m pip install pytest

# Disposable data only: raw FDTD scratch + pytest tmp. Published runs in
# workspace/runs are the design record (AGENTS.md) and are kept.
clean:
	$(PYTHON) -c "import shutil,pathlib,os; roots=[pathlib.Path(os.environ.get('LOCALAPPDATA',''))/'antennaai'/'runs', pathlib.Path('workspace/.pytest-tmp')]; [shutil.rmtree(p, ignore_errors=True) for r in roots if r.exists() for p in r.glob('*') if p.is_dir()]"