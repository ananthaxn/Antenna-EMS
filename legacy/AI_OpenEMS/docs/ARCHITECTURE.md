# Architecture

## Two products, one library (pcbai pattern)

```
                  language                    numeric params
  User ──────────► agent/ (Ollama qwen3:8b) ──► core/runner ──► core/antennas ──► openEMS FDTD
   ▲                    ▲                            │               (CSX, mesh,
   │  events/metrics    │ knowledge                  │ validated      ports, NF2FF)
   └────────────────────┴────────────────────────────┘
                 cli.py (Product A: `run`)  vs  agent+gui (Product B)
```

- **Product A** — `antennaai.cli run`: deterministic, no LLM. Same facade.
- **Product B** — `antennaai.cli agent` / `antennaai.gui`: the model only ever
  proposes numeric parameters. It cannot touch geometry, files, or solver flags.

## Module map

| Module | Role |
| --- | --- |
| `config.py` | Paths (derived, no username pinning), DLL bootstrap, thread count |
| `core/common.py` | Run dirs, FDTD execution, plots, NF2FF helpers, artifact publishing |
| `core/antennas.py` | `simulate_patch/dipole/vivaldi/horn` — geometry + post-processing |
| `core/runner.py` | Parameter range validation + dispatch; the only entry the agent gets |
| `core/feasibility.py` | Physics pre-checks (Chu limit, aperture gain, band sanity) |
| `core/knowledge.py` | Curated prior-campaign presets + Sim/ archive scanner |
| `agent/brain.py` | Ollama chat, tool-call recovery from prose, regex design parsing |
| `agent/tools.py` | LLM tool schemas, dispatch, scoring, spec checks |
| `agent/session.py` | Design loop: parse → feasibility → iterate → best → specs |
| `gui/app.py` | PySide6 studio: prompt/history left, metrics+plots center, events right |

## openEMS integration

- Install: `tools/openEMS` (v0.0.36 MSVC build from thliebig/openEMS-Project
  releases) with bundled `python/` wheels for CPython 3.11 (`.venv`).
- `config.ensure_openems_dll_path()` adds the DLL dir + PATH **before** any
  `CSXCAD`/`openEMS` import; preflight verifies it.
- **v0.0.36 API deltas vs the old `Sim/` scripts** (adapted in `core/`):
  - `FDTD.Run(sim_path, numThreads=N)` — the old `options="-t N"` is gone.
  - `FDTD.AddEdges2Grid(primitives, dirs)` — primitives positional now.
  - `port.CalcPort(...)` returns nothing; results are attributes
    (`uf_tot`, `if_tot`, `uf_ref`, `uf_inc`).
  - `nf2ff.CalcNF2FF(...)` returns an `nf2ff_results` object (`Dmax`, `E_norm`).

## Data flow per run

1. `runner.run_antenna(type, params)` validates ranges → `core/antennas`.
2. Builder builds CSX + mesh (convention: λ_min/20, edges2grid, SmoothMesh 1.4),
   port(s), NF2FF box; writes `antenna.xml`.
3. `common.run_fdtd` runs the solver synchronously (`numThreads=THREADS`).
   No watcher threads — see STATUS.md for the incident that taught us this.
4. Post: `CalcPort` → S11/VSWR/bandwidth; `CalcNF2FF` → realized gain, pattern cut.
5. `common.finalize_run` publishes metrics.json + plots to `workspace/runs/<name>`;
   raw multi-GB data stays in `%LOCALAPPDATA%\antennaai\runs`.

## Why local scratch for raw data

The project lives in OneDrive. openEMS dumps hundreds of MB per face per run
(time-domain NF2FF fields); syncing those live stalled runs and multiplied disk
use (11 GB accumulated within the first hour of testing). Old campaigns wrote to
`C:\Sim` (local disk) — same pattern is preserved here.
