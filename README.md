# Antenna Studio

Chat-driven antenna design with **real openEMS FDTD simulations** — the antenna
sibling of Fanout Studio. You describe what you want in a chat box ("design a
10.5 GHz patch on RT5880"), a local LLM plans, tool calls set parameters and run
actual solvers, and the **antenna is drawn live on the panel** as it is being
built: geometry view, parameter state, S11/gain/VSWR of every run.

Same architecture as Fanout Studio (`C:\Users\anant\src\fanout-v04`): a local
FastAPI server, LibreChat's own web client, an agent loop with guarded tools,
honest turn accounting, and `make` as the only work interface.

## What it can design (and actually simulate)

| Type | Builder | Notes |
|---|---|---|
| Microstrip patch | Bahl & Trivedi sizing, inset feed, auto-correction | best for 1-40 GHz links |
| Dipole | 0.47λ center-fed, 2 mm gap | sanity/omni roles |
| Vivaldi | exponential tapered slot (150-strip), cavity + radial stub | UWB end-fire |
| Pyramidal horn | WR-42 feed, aperture-gain ceiling check | ~20 dBi class at 24 GHz |

Every simulation is a real openEMS v0.0.36 FDTD run (bundled in `tools/openEMS`):
λ_min/20 meshing with edge lines, PML_8 boundaries, Gaussian excitation, S11 +
VSWR + bandwidth from the port, mismatch-corrected realized gain from the NF2FF
box. Fast profile for exploration, full profile for the final confirmation run.

## Prerequisites

- Windows x64, **Python 3.11** (`py -3.11`), GNU make
- Node 18+ (web client build only)
- An OpenAI-compatible model backend: Ollama (default, `http://127.0.0.1:11434`),
  LM Studio, llama.cpp, vLLM, OpenRouter, ... (see `.env.example` in `antennaai/`)
- openEMS is bundled — nothing to install

## Quick start

```bat
cd C:\Users\anant\src\antenna-v01\antennaai
make install      &:: venv (Python 3.11) + package + bundled openEMS wheels
make preflight    &:: solver, imports, dirs, model backend — must PASS
make selftest     &:: one real 2.45 GHz dipole FDTD, end to end (~30 s)
make web          &:: build the client once, serve http://127.0.0.1:8738, open browser
```

Then just ask: *"design a patch antenna at 10.5 GHz on RT5880 and verify S11
below -10 dB"* — the design appears in the panel, the agent iterates, every run
lands in the ledger with plots.

Deterministic, no-LLM path: `make run TYPE=patch FREQ_GHZ=10.5`.

## Where your work lives

| What | Where |
|---|---|
| Designs (params, targets, run ledger, preview SVG, published runs) | `%LOCALAPPDATA%\antennaai\workspace\designs\<Name>\` |
| Raw FDTD scratch (multi-GB .h5 — disposable) | `%LOCALAPPDATA%\antennaai\runs\` (override `ANTENNAAI_RUNS_ROOT`) |
| Chats, projects, documents, saved prompts | `%LOCALAPPDATA%\antennaai\projects\projects.sqlite3` |
| API keys / model config | `%LOCALAPPDATA%\antennaai\ai.json` (never in the repo) |
| Turn logs (survive chat deletion) | `%LOCALAPPDATA%\antennaai\logs\turns\` |

**File boundary rule** (learned the hard way, see `legacy/AI_OpenEMS/docs/STATUS.md`):
raw solver output must never be written into a synced folder (OneDrive stalled
runs and multiplied disk use). Only small artifacts — metrics.json, plots,
antenna.xml — are published, into the design directory.

## In this repository

- `antennaai/` — the product (Python package, web client, tests, tools)
- `tools/openEMS/` — the bundled solver install (v0.0.36, cp311 wheels). Replace, don't edit.
- `legacy/AI_OpenEMS/` — the previous project exactly as it was on `D:\AI_OpenEMS`
  (paused state, stale venv, uncommitted GUI WIP). Kept as reference; the
  simulation core was ported from here into `antennaai/src/antennaai/core/`.
- `takeout/` — project-relevant material recovered from the Google Takeout
  (105 GB on `D:\Google Takeout`): the Arduino antenna-controller firmware
  (final UNO sketch + variants + 7-page manual), the RF measurement corpus
  (USV S-band S11 CSVs, 315 MHz J-pole sweep, 24 GHz horn chamber SOP, NSTL
  proposal), the quartz slotted-waveguide openEMS scripts, Luneburg lens
  generators, and the engineering-projects report. The knowledge base cites
  these measurements; `antennaai` can read the text files via `read_document`.

## The two products

- **Product A** — `make run`: one deterministic simulation, no LLM. Reproducible.
- **Product B** — `make web` / `make gui`: the conversational studio. The LLM
  only ever proposes numeric parameters through validated tools
  (`runner.PARAM_RANGES`); all solver work happens in `core/`, exactly as in the
  legacy project's governance model.

## Honesty rules

- Resonance is reported at the frequency actually measured, never the target.
- A pass means the FDTD result met the spec in `metrics.json`.
- The agent never claims specs are met without a run; a failed or dropped tool
  call turns the turn into a visible warning, never a silent success.
- Destructive actions (deleting runs) need your explicit approval — typed in
  chat naming the run, or via the approval card.
