# STATUS

Last updated: 2026-08-28 (code-review fix session)

## Working now (evidence: commands + output)

- `make preflight` → PREFLIGHT PASS (openEMS v0.0.36 at tools/openEMS, bindings
  import, Ollama reachable with qwen3:8b, archive present, 32 threads).
- `make test` → 36 passed (fast, no FDTD).
- `make selftest` → SELFTEST PASS: dipole 2.45 GHz, S11 −20.95 dB @ 2.36 GHz,
  gain 2.8 dBi, 26.7 s wall clock, artifacts published to workspace/runs.
- End-to-end agent (`make agent PROMPT="...dipole 2.45 GHz, S11 below -10 dB..."
  --fast --iters 4`) → qwen3:8b called `run_dipole_simulation` with
  freq=2.45/length=57.51 mm (its own 0.47λ computation), FDTD 24 s at ~99 MC/s,
  S11 −20.9 dB @ 2.36 GHz, gain 2.8 dBi → specs met, best design reported.
  Run record: `workspace/runs/dipole_agent_it1_20260827_205731`.
- GUI offscreen smoke: MainWindow constructs, lists runs, loads metrics table.
- 2026-08-28 full-code review fix session: `make test` → 42 passed (6 new: patch
  sweep bounds, dipole mesh bounds, malformed-LLM-JSON tolerance, run-dir
  uniqueness). Git initialized (Sim/, tools/openEMS/, .venv/ ignored).

## Known limitations / next steps

- **Antenna set**: patch, dipole, vivaldi, horn. Not yet ported: slotted
  waveguide, N-element arrays/steering, 4x4 AERIS (16-port), 315 MHz J-pole,
  Elmer thermal coupling. Port from `Sim/*.py` on demand, one tested builder
  each.
- **Vivaldi runtime**: full-mode sweeps take ~15–45 min; the agent should use
  `fast_mode` iterations and a final full run (not yet automatic).
- **Agent max iterations**: default 4; complex multi-band designs need more.
- **Progress streaming**: FDTD progress is not streamed live (watcher threads
  removed — see incident below). GUI updates per completed simulation.
- **Pattern normalization**: E-plane cut only; no 3D pattern or HPBW/sidelobe
  metrics yet (prior scripts had them — port with the array builder).
- **Thermal**: not implemented here; prior analytical model was fake physics
  anyway. Elmer coupling is a separate future product.

## Incident log (rules learned the hard way)

1. **2026-08-27 — OneDrive raw-data flood.** Early sanity runs wrote raw FDTD
   output into the OneDrive-synced project folder; 11 GB accumulated and runs
   stalled. Rule added: raw data to `%LOCALAPPDATA%\antennaai\runs`, only small
   artifacts published (AGENTS.md "File boundaries", `core/common.finalize_run`).
2. **2026-08-27 — Dipole default length ×1000.** The default length formula had
   a double unit conversion → 57.5 m "dipole"; symptoms: 12-minute runs, 14 GB
   RAM, garbage metrics. Fixed (`default_dipole_length`) and pinned by
   `tests/test_dipole_math.py`; selftest uses the default path so a regression
   fails fast.
3. **2026-08-27 — v0.0.36 binding API deltas.** Old `Sim/` scripts use
   `Run(options="-t N")`, `AddEdges2Grid(properties=...)`, tuple-returning
   `CalcPort`; all adapted in `core/` (see docs/ARCHITECTURE.md).
4. **2026-08-28 — `make clean` deleted the design record.** It also wiped
   `workspace/runs`, contradicting TUTORIAL.md ("published artifacts are
   kept"). Clean now purges only the raw FDTD scratch + pytest tmp; published
   runs stay. Found in the 2026-08-28 full-code review; git initialized the
   same day (baseline commit `5fe6214` precedes the fixes).
