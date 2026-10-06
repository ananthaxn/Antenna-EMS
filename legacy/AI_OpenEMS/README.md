# AntennaAI Studio — AI-driven antenna & RF simulation on openEMS

Local AI agents that design and verify antennas with real openEMS FDTD
simulations, seeded with the knowledge of every campaign run in `Sim/`
(Vivaldi UWB, AERIS-10E patches & arrays, 24 GHz horns, 315 MHz collinears,
USV S-band link, slotted waveguide).

Same architecture as the AI PCB designer (`pcbai`): a local Ollama model that
only translates language into **numeric tool calls**, a tested core facade that
owns all solver work, a desktop GUI, and `make` as the only interface.

```
AGENTS.md            governance (rules enforced by programs, not prose)
Makefile             the only interface: preflight / test / selftest / run / agent / gui
src/antennaai/
  core/              THE FACADE — only place that imports CSXCAD/openEMS
  agent/             Ollama brain, tool schemas, design loop
  gui/               AntennaAI Studio (PySide6)
tools/openEMS/       openEMS v0.0.36 + Python 3.11 wheels (local install)
Sim/                 READ-ONLY archive of prior campaigns (~215 GB)
workspace/runs/      published artifacts per run (metrics.json + plots; KBs each)
.venv/               Python 3.11 environment (matches openEMS wheel ABI)
```

## Quick start

```bat
make preflight          :: environment gate — run this first
make test               :: fast unit tests (no FDTD)
make selftest           :: one real dipole FDTD through the facade (~30 s)
make gui                :: AntennaAI Studio desktop app
```

Design with AI from the CLI:

```bat
make agent PROMPT="Design a patch at 10.5 GHz on RT5880, S11 <= -15 dB" ITERS=4
make agent PROMPT="2.4 GHz dipole, S11 below -12 dB, then a 24 GHz horn with 18 dBi" FAST=1
```

Deterministic simulation without AI (Product A):

```bat
make run TYPE=patch FREQ=2.4 EXTRA="sub_er=4.3 sub_h=1.524"
make run TYPE=horn FREQ=24
make run TYPE=dipole FREQ=2.35 FULL=1   :: production accuracy (default is fast mode)
```

## Where results live

- `workspace/runs/<tag>_<timestamp>/metrics.json` — every metric the run produced
  (S11, resonance, bandwidth, realized gain) plus `s11.png` / `pattern.png`.
- Raw FDTD data (multi-GB field dumps) goes to `%LOCALAPPDATA%\antennaai\runs`
  — **never** into this OneDrive-synced folder (see AGENTS.md "File boundaries").
  `make clean` purges the raw scratch; published runs in `workspace/runs`
  (the design record) are kept.

## The two products (pcbai rule)

- **Product A** — `make run ...` deterministic simulations. No LLM anywhere.
- **Product B** — `make agent ...` / `make gui` conversational design. The model
  proposes numeric parameters through `run_*_simulation` tools; validation, meshing,
  FDTD, and post-processing are all `antennaai.core` code with unit tests.
- They share `src/antennaai/core/` only.

## AntennaAI Studio (`make gui`)

Three-column desktop app (dark theme):

- **Left** — AI design brief (natural-language prompt, iteration budget) and a
  direct-simulation form generated from `core/runner.PARAM_RANGES` (every
  parameter is an opt-in override with range-checked spinboxes; unchecked means
  the facade auto-sizes it). Run history lists every published run with its
  key metrics; "Open run folder" reveals it in Explorer.
- **Center** — metric chips (S11, resonance, gain, bandwidth, VSWR, runtime),
  S11 + pattern plots, and the run's parameters. Colour coding always names its
  criterion (session target vs the campaign −10 dB rule) — no unstated claims.
- **Right** — structured AI activity log: the brief the AI parsed, feasibility
  verdict, every iteration's tool call and measured result (best run starred),
  and the final verdict. "Reuse best parameters" prefills the next brief from
  the session's best design. A Cancel button stops the agent between
  iterations (an in-flight FDTD run always finishes and publishes).

## Prior-campaign knowledge

`make knowledge` prints exactly what the agent sees: curated best-known designs
(`docs/PRIOR_RUNS.md` has the full story), conventions distilled from the archive,
and an inventory of the 100+ scripts/result folders in `Sim/`.

## Requirements

Windows x64, Python 3.11 (venv provided), Ollama with `qwen3:8b`
(`ollama pull qwen3:8b`). If that exact tag is not pulled, the agent and GUI
automatically fall back to the best installed local model and say so.
NVIDIA/AMD not required (CPU FDTD, 32 threads, ~20-110 MC/s on this machine).
