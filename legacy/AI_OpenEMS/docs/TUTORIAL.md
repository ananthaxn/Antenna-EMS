# Tutorial — from zero to an AI-designed antenna

## 0. One-time setup (already done on this machine)

```bat
py -3.11 -m venv .venv
make install      :: pip install -e . + pytest (openEMS wheels are in tools/openEMS/python)
ollama pull qwen3:8b
```

## 1. Always start here

```bat
make preflight
```
Every check must print `[OK]`. If bindings fail, `tools/openEMS` is missing or
moved; if Ollama fails, start it or `ollama pull qwen3:8b`.

## 2. Prove the toolchain (30 s)

```bat
make selftest
```
Runs one real dipole FDTD through the facade. Expect S11 < 0 dB, gain 2–3 dBi,
and a new folder in `workspace/runs/` containing `metrics.json` + `s11.png`.

## 3. Your first AI design

```bat
make agent PROMPT="Design a patch antenna at 10.5 GHz on RT5880 (er=2.2, h=1.575mm), S11 <= -15 dB" ITERS=3
```

What happens: the model parses the spec → feasibility check → it calls
`run_patch_simulation` with numeric parameters (patch dims auto-corrected to
Bahl & Trivedi sizes if >20% off) → reads real metrics → adjusts parameters →
stops on specs or max iterations. The best run's folder is printed at the end.

## 4. Read the results

Open `workspace/runs/<best_run>/metrics.json` — all numbers, no interpretation:

```json
{"min_s11_dB": -20.9, "resonance_ghz": 2.36, "realized_gain_dBi": 2.8, ...}
```

`s11.png` / `pattern.png` sit next to it. Or just double-click
`antenna-studio.bat` — the GUI lists every run with metrics and plots, and has
the same agent behind a chat panel.

## 5. Talk to it like a designer

Good prompts name the physics: type, band, substrate, S11/gain targets:

- "Vivaldi for 1.5–6.5 GHz on the golden FR-4 config, best S11 in band"
- "24 GHz horn, 18 dBi, aperture under 80 mm" (feasibility will police the area)
- "Redo the USV omni: 2.35 GHz dipole, S11 below -12 dB"

The agent starts from curated prior-campaign results (`make knowledge` shows
exactly what it knows). It cannot invent results — every number it reports came
from a metrics.json in a run folder you can open.

## 6. Deterministic runs (no AI)

```bat
make run TYPE=dipole FREQ=2.35 EXTRA="length_mm=52.62"
make run TYPE=vivaldi FREQ=3 EXTRA="stub_R=6 cross_offset=6"
```

## 7. Housekeeping

- Raw FDTD data piles up in `%LOCALAPPDATA%\antennaai\runs` — `make clean`
  purges it (published artifacts in workspace/runs are kept unless you delete
  them yourself).
- `make test` after any change to `core/`; `make test-full` before claiming a
  solver-path change works (it runs a real FDTD).
- Rules you should not break are in `AGENTS.md` — enforced where possible.
