# Changelog

All notable changes to Antenna Studio. Versions follow [semver].
Dates are the day the release was cut.

## [0.1.0] - 2026-10-06

First release. The antenna sibling of Fanout Studio, rebuilt from the legacy
`AI_OpenEMS` project (D:\AI_OpenEMS) onto the same architecture as
`fanout-v04`.

### Added
- Web studio: LibreChat client (v0.8.8-rc3, vendored) + FastAPI backend on
  127.0.0.1:8738, local-only Host/Origin enforcement, resumable SSE turns,
  approval cards, projects/chats/documents/prompts in one sqlite store.
- The **antenna panel**: the design is drawn live as it is built — SVG build
  view per family (patch stackup + top view, dipole, vivaldi, horn), metrics
  strip (S11 / gain / VSWR / f_res) per design, refresh after every reply.
- 28 agent tools over one design per chat: parameters, targets, presets,
  feasibility, analytic sizing, knowledge search, documents, memory,
  link budget, sweeps, and real FDTD runs (`run_simulation` fast/full).
- Real openEMS v0.0.36 integration ported byte-identical from the legacy
  project: patch (Bahl & Trivedi + inset correction), dipole (0.47λ),
  vivaldi (exponential slot), horn (WR-42, aperture-gain ceiling).
- Design store with per-turn undo snapshots, run ledger with scoring
  (gain − 2 dB per dB above −15 dB S11), trash, preview versioning.
- Confirm gate: `delete_run` / `delete_all_runs` need the person's explicit
  sign-off (typed message naming the run, or the approval card).
- Curated knowledge base from the 2025–2026 campaigns (Vivaldi golden,
  AERIS-10E patch, USV S-band, 24 GHz horn, 315 MHz J-pole) + measured-context
  lines recovered from the Google Takeout.
- `make` interface: install / preflight / selftest / test / test-full /
  test-ci / run / agent / knowledge / web / webdev / gui / clean.
- Pytest suite with hermetic isolation (throwaway data root, network guard);
  slow real-FDTD tests behind `-m slow`; known-failures ratchet in CI.

### Inherited (ported, proven in the legacy project)
- The v0.0.36 binding adaptations: `FDTD.Run(numThreads=)`, positional
  `AddEdges2Grid`, attribute-style `CalcPort` results, `nf2ff_results` object.
- The file-boundary rule: raw solver data only in local scratch; small
  artifacts published next to the design.
