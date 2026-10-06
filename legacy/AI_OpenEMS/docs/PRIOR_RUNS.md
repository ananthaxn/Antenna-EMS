# Prior runs — campaign knowledge distilled from `Sim/`

This folder's `Sim/` archive (~215 GB, ~50 scripts, ~50 result folders) is the
accumulated simulation history that `core/knowledge.py` seeds the agent with.
Summary of the campaigns:

## 1. Vivaldi UWB (dominant campaign)
Iterating from a KiCad reference toward matched broadband tapered-slot antennas:
RT5880 180×200 mm board (corrected balun, radial stub), then FR-4 90×150 mm with
"winning parameters" r2=6.0, stub_R=6.0, cross_offset=6.0, cavity_y=−40
(`Vivaldi_2to6GHz_Golden.py`, band 1.5–6.5 GHz). Chains of `_v2/_Fixed/_Golden/
_Final/_Production` variants; CST cross-checks attempted.

## 2. Patches & arrays at 10.5 / 9.5 GHz (AERIS-10E)
- `patch_10p5GHz.py`: 11.3×9.3 mm on RT5880 1.575 mm.
- `AERIS10E_4x4_Phase1.py`: 4×4, patch 9.538×7.636 mm, pitch 14.14 mm, er=4.5,
  h=1.1988 mm, 16 ports.
- `array_8x16_9p5GHz.py`: 8×16 with steering cases (Bahl & Trivedi sizing).
- `slotted_wg.py`: 32×16 slotted waveguide at 10.5 GHz with sanity/balanced/full
  profiles — the origin of the "profile" pattern the agent still uses.

## 3. 24 GHz pyramidal horns
WR-42 feed, 60×45 mm aperture, 50 mm flare (~20 dBi class); a 2-hour high-gain
run (100×75 mm aperture) post-processed from dumps; enclosure studies.

## 4. 315 MHz collinear / J-pole
~25 iteration folders. Best logged: J-pole stub_len=266.48 mm → S11 −11.16 dB,
Z = 82−j20 (`Sim_Optimize_315_work/optimization_log.csv`).

## 5. USV / GCS S-band 2.35 GHz COFDM link (best documented)
- GCS patch element W=41.0 / L=27.75 / inset 8.0 mm → S11 −11.63 dB, array
  10.51 dBi; final 4×2 dual-slant panel 48.1×46.2 mm er=2.55 → S11 ≤ −13.1 dB,
  ~14.8 dBi.
- USV dipole L=52.62 mm → S11 −14.22 dB; final 4-el collinear (59.2 mm elements,
  5.8 mm dia, 62.5 mm spacing, 32.8 mm choke) S11 ≤ −11.6 dB over 2.2–2.5 GHz,
  ~7.8 dBi.
- Link budget: +6.2 dB margin at 1 km (baseline), +12.4 dB with dual-pol MRC.
- `GPU_FDTD_SETUP.txt` evaluated gprMax/fDTDx; **openEMS stayed authoritative**.

## 6. Tooling history
`RF_Agent.py` (CLI agent) → superseded by `AntennaAI_GUI` (FastAPI+Ollama, 3
antenna types) → superseded by **this project** (pcbai architecture, v0.0.36
bindings, knowledge-injected agent, tested facade). The GUI's hardcoded
`C:\Sim` paths and the emulated-FDTD fallback (used once when Windows
Application Control blocked the .pyd bindings) are both obsolete here.

## Conventions carried forward
- Mesh λ_min/20 in dielectric; metal edges on grid; SmoothMesh ratio 1.4.
- PML_8 boundaries; Gaussian excitation fc≈0.5·bandwidth; 201–801 eval points.
- S11 ≤ −10 dB, VSWR < 2, realized gain = D·(1−|S11|²).
- One self-contained run folder per simulation; compliance txt summaries;
  best geometries as JSON; individual PNGs (no dashboards).
