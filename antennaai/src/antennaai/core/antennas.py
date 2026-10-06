"""The tested facade over openEMS: one simulate_<type> per antenna type.

Rules (AGENTS.md):
- No LLM code imports CSXCAD/openEMS directly. Only this package does.
- Every parameter a model may set must be in runner.VALID_PARAMS with a range check.
- Numerics ported from the proven Sim/ archive scripts (AntennaAI_GUI/sim_engine.py,
  Horn_24GHz_20dBi.py) and adapted to openEMS v0.0.36 bindings (Run(numThreads=...),
  AddEdges2Grid(primitives, dirs)).
"""
import numpy as np

from .. import config
from ..config import ensure_openems_dll_path
from . import common

# The C bindings (CSXCAD/openEMS) are imported lazily (see _solver()): this
# module's pure-Python math (calc_patch_dimensions, sweep bounds, ...) must
# stay importable on machines where the solver DLL is not loadable (e.g. App
# Control policy), so `make test` collection never depends on the DLL.
_solver = None


def _load_solver():
    """Import the openEMS bindings once; raises with a preflight pointer if absent."""
    global _solver
    if _solver is not None:
        return _solver
    ensure_openems_dll_path()
    import CSXCAD
    import openEMS
    openEMS.physical_constants.C0  # noqa: B018
    _solver = {
        "ContinuousStructure": CSXCAD.ContinuousStructure,
        "openEMS": openEMS.openEMS,
        "C0": openEMS.physical_constants.C0,
        "EPS0": openEMS.physical_constants.EPS0,
    }
    return _solver


# Inset-feed notch loading: resonance factor applied to auto-sized patch
# length (measured on this machine: run patch_20260828_104749).
PATCH_INSET_LEN_FACTOR = 0.93


C_VAC = 299792458.0  # m/s — same constant openEMS.physical_constants.C0 exports


def calc_patch_dimensions(freq_ghz: float, sub_er: float, sub_h: float) -> tuple:
    """Analytical patch W/L from Bahl & Trivedi (as used across the Sim/ archive)."""
    f0 = freq_ghz * 1e9
    c0_mm = C_VAC * 1e3
    W = (c0_mm / (2 * f0)) * np.sqrt(2.0 / (sub_er + 1))
    er_eff = ((sub_er + 1) / 2 + (sub_er - 1) / 2 * (1 + 12 * sub_h / W) ** -0.5)
    dL = (0.412 * sub_h * (er_eff + 0.3) * (W / sub_h + 0.264)
          / ((er_eff - 0.258) * (W / sub_h + 0.8)))
    L = c0_mm / (2 * f0 * np.sqrt(er_eff)) - 2 * dL
    return round(float(W), 2), round(float(L), 2)


def correct_patch_dims(freq_ghz, patch_W, patch_L, sub_er, sub_h):
    """Override dimensions that are >20% off analytical resonance.

    Auto-sized lengths include the inset-notch compensation factor: the feed
    notch pulls f0 down ~7% (measured: run patch_20260828_104749, 2.41 -> 2.23
    GHz at identical W/L). Explicit user/model dimensions inside the 20%
    window are used as-is; the design loop compensates via its own iterations.
    """
    ideal_W, ideal_L = calc_patch_dimensions(freq_ghz, sub_er, sub_h)
    ideal_L = round(ideal_L * PATCH_INSET_LEN_FACTOR, 2)
    if patch_W is None or patch_L is None:
        return ideal_W, ideal_L, None
    w_err = abs(patch_W - ideal_W) / max(ideal_W, 0.1)
    l_err = abs(patch_L - ideal_L) / max(ideal_L, 0.1)
    if w_err > 0.2 or l_err > 0.2:
        note = (f"Auto-corrected patch size from {patch_W}x{patch_L} mm to "
                f"{ideal_W}x{ideal_L} mm for {freq_ghz} GHz on er={sub_er}")
        return ideal_W, ideal_L, note
    return patch_W, patch_L, None


def _patch_resonance_idx(freqs_hz, s11, freq_ghz):
    """Minimum of S11 nearest the design frequency."""
    band = np.abs(freqs_hz - freq_ghz * 1e9) <= 0.25 * freq_ghz * 1e9
    idx = np.where(band)[0]
    if len(idx) < 5:
        return int(np.argmin(s11))
    return int(idx[np.argmin(s11[idx])])


def patch_sweep_bounds(freq_ghz: float) -> tuple:
    """(f_start, f_stop, excitation_fc) that stay positive at low frequencies.

    Sweep half-width is min(1 GHz, f0/2), so freq_ghz down to the PARAM_RANGES
    floor of 0.1 GHz still yields a valid positive band; above 2 GHz the
    classic +/-1 GHz sweep with fc=0.5 GHz is preserved unchanged.
    """
    f0 = freq_ghz * 1e9
    sweep = min(1.0e9, 0.5 * f0)
    return f0 - sweep, f0 + sweep, sweep / 2


def simulate_patch(freq_ghz=2.4, patch_W=None, patch_L=None, sub_er=4.3,
                   sub_h=1.524, sub_W=80.0, sub_L=80.0, fast_mode=False,
                   run_tag="patch") -> dict:
    """Rectangular grounded microstrip patch with inset-fed edge lumped port."""
    srv = _load_solver()
    ContinuousStructure, openEMS, EPS0 = srv["ContinuousStructure"], srv["openEMS"], srv["EPS0"]
    unit = 1e-3
    f0 = freq_ghz * 1e9
    f_start, f_stop, fc = patch_sweep_bounds(freq_ghz)
    c0_mm = C_VAC * 1e3

    patch_W, patch_L, correction = correct_patch_dims(freq_ghz, patch_W, patch_L, sub_er, sub_h)
    if correction:
        print(f"[antennaai] {correction}")

    run_dir = common.new_run_dir(run_tag)
    print(f"[antennaai] Patch FDTD @ {freq_ghz} GHz — W={patch_W} L={patch_L} er={sub_er}")

    nrts = 150000 if not fast_mode else 80000
    end_crit = 1e-6 if not fast_mode else 1e-5
    FDTD = openEMS(NrTS=nrts, EndCriteria=end_crit)
    FDTD.SetGaussExcite(f0, fc)
    FDTD.SetBoundaryCond(["PML_8"] * 6)
    CSX = ContinuousStructure()
    FDTD.SetCSX(CSX)
    grid = CSX.GetGrid()
    grid.SetDeltaUnit(unit)

    lam_min = c0_mm / f_stop / np.sqrt(sub_er)
    mres = lam_min / 20
    fres = sub_h / 4

    notch_W = max(1.0, min(3.0, 0.25 * patch_L))
    inset = round(max(0.33 * patch_L, notch_W + 2 * fres), 2)
    y_in = -patch_L / 2 + inset
    print(f"[antennaai] Inset feed — depth {inset:.2f} mm, notch {notch_W:.2f} mm")

    xpts = np.concatenate([
        np.linspace(-sub_W / 2, sub_W / 2, 30),
        np.array([-patch_W / 2 - mres, -patch_W / 2, -patch_W / 2 + mres,
                  patch_W / 2 - mres, patch_W / 2, patch_W / 2 + mres,
                  -notch_W / 2, notch_W / 2])])
    grid.AddLine("x", np.unique(np.round(xpts, 4)).tolist())
    y_port_bot = y_in - fres
    y_port_top = y_in
    ypts = np.concatenate([
        np.linspace(-sub_L / 2, sub_L / 2, 30),
        np.array([-patch_L / 2 - mres * 2, y_port_bot, y_port_top,
                  patch_L / 2 - mres, patch_L / 2, patch_L / 2 + mres])])
    grid.AddLine("y", np.unique(np.round(ypts, 4)).tolist())
    zpts = np.concatenate([
        np.linspace(-sub_h * 4, 0, 7),
        np.linspace(0, sub_h, 10),
        np.linspace(sub_h, sub_h + 40, 25)])
    grid.AddLine("z", np.unique(np.round(zpts, 4)).tolist())

    substrate = CSX.AddMaterial("Substrate", epsilon=sub_er,
                                kappa=0.002 * 2 * np.pi * f0 * EPS0 * sub_er)
    substrate.AddBox(priority=1, start=[-sub_W / 2, -sub_L / 2, 0],
                     stop=[sub_W / 2, sub_L / 2, sub_h])
    ground = CSX.AddMetal("GND")
    ground.AddBox(priority=10, start=[-sub_W / 2, -sub_L / 2, 0],
                  stop=[sub_W / 2, sub_L / 2, 0])
    patch = CSX.AddMetal("Patch")
    patch.AddBox(priority=10, start=[-patch_W / 2, -patch_L / 2, sub_h],
                 stop=[-notch_W / 2, y_in, sub_h])
    patch.AddBox(priority=10, start=[notch_W / 2, -patch_L / 2, sub_h],
                 stop=[patch_W / 2, y_in, sub_h])
    patch.AddBox(priority=10, start=[-patch_W / 2, y_in, sub_h],
                 stop=[patch_W / 2, patch_L / 2, sub_h])

    port = FDTD.AddLumpedPort(1, 50, [-notch_W / 2, y_port_bot, 0],
                              [notch_W / 2, y_port_top, sub_h], "z",
                              excite=True, priority=5)
    lam0 = c0_mm / f0
    # The NF2FF box contains the substrate/ground plane below the patch; this
    # matches the official openEMS patch tutorial (full-domain box for a
    # stacked patch) and is validated by the measured patch runs of
    # 2026-08-28 (3-9 dBi, consistent with single-patch physics).
    nf2ff = common.nf2ff_box_snapped(
        FDTD, grid,
        (-(patch_W / 2 + 0.12 * lam0), patch_W / 2 + 0.12 * lam0),
        (-(patch_L / 2 + 0.12 * lam0), patch_L / 2 + 0.12 * lam0),
        (-2 * sub_h, sub_h + 0.25 * lam0))
    CSX.Write2XML(str(run_dir / "antenna.xml"))

    common.run_fdtd(FDTD, run_dir, nrts)

    f_eval = np.linspace(f_start, f_stop, 501 if not fast_mode else 201)
    port.CalcPort(str(run_dir), f_eval)
    s11 = common.s11_db_from_port(port)
    idx_res = _patch_resonance_idx(f_eval, s11, freq_ghz)
    idx_f0 = int(np.argmin(np.abs(f_eval - f0)))
    gamma_res = port.uf_ref[idx_res] / port.uf_inc[idx_res]
    gain = common.realized_gain_dbi(nf2ff, run_dir, float(f_eval[idx_res]),
                                    gamma_res, center=[0, 0, sub_h * unit])

    freqs_ghz = f_eval / 1e9
    common.plot_s11(freqs_ghz, s11, run_dir / "s11.png",
                    f"Patch S11 — res {f_eval[idx_res] / 1e9:.2f} GHz (W={patch_W} L={patch_L} mm)")
    pattern_path = None
    try:
        theta, cut_db = common.pattern_cut_db(nf2ff, run_dir, float(f_eval[idx_res]),
                                              phi_deg=0.0, center=[0, 0, sub_h * unit])
        common.plot_pattern(theta, cut_db, run_dir / "pattern.png",
                            f"E-plane @ {f_eval[idx_res] / 1e9:.2f} GHz")
        pattern_path = str(run_dir / "pattern.png")
    except Exception as exc:
        print(f"[antennaai] pattern warning: {exc}")

    metrics = {
        "antenna_type": "patch",
        "run_dir": str(run_dir),
        "dimension_note": correction,
        "parameters": {"freq_ghz": freq_ghz, "patch_W_mm": patch_W,
                       "patch_L_mm": patch_L, "sub_er": sub_er, "sub_h_mm": sub_h,
                       "inset_mm": inset},
        "s11_at_f0_dB": round(float(s11[idx_f0]), 2),
        "min_s11_dB": round(float(s11[idx_res]), 2),
        "resonance_ghz": round(float(f_eval[idx_res] / 1e9), 3),
        "bandwidth_10db_mhz": round(common.bandwidth_10db_mhz(f_eval, s11, idx_res), 1),
        "vswr_at_res": round(common.vswr_from_gamma(gamma_res), 2),
        "realized_gain_dBi": round(gain, 2),
        "plots": {"s11": str(run_dir / "s11.png"), "pattern": pattern_path},
    }
    common.write_metrics(run_dir, metrics)
    metrics = common.finalize_run(metrics)
    print(f"[antennaai] Done — S11={metrics['min_s11_dB']} dB @ {metrics['resonance_ghz']} GHz, "
          f"gain={metrics['realized_gain_dBi']} dBi")
    return metrics


def default_dipole_length(freq_ghz: float) -> float:
    """Half-wave dipole length in mm (~0.47*lambda)."""
    c0_mm = C_VAC * 1e3  # mm/s
    return round(c0_mm / (freq_ghz * 1e9) * 0.47, 2)


def dipole_grid_params(length_mm: float) -> tuple:
    """(z extent, z step) keeping the line count bounded for very long dipoles.

    Short dipoles keep the proven 2.5 mm step; above ~1 m length the step
    grows with extent so a 30 MHz-class dipole stays a normal-size mesh.
    """
    ext = max(75.0, length_mm * 1.3)
    step = max(2.5, ext / 400.0)
    return ext, step


def dipole_sweep_bounds(freq_ghz: float) -> tuple:
    """(f_start, f_stop, excitation_fc) that stay positive at low frequencies.

    Sweep half-width is min(0.5 GHz, f0/2), so freq_ghz down to the
    PARAM_RANGES floor of 0.03 GHz still yields a positive band.
    """
    f0 = freq_ghz * 1e9
    sweep = min(0.5e9, 0.5 * f0)
    return f0 - sweep, f0 + sweep, sweep / 2


def simulate_dipole(freq_ghz=2.45, length_mm=None, wire_radius_mm=0.5,
                    fast_mode=False, run_tag="dipole") -> dict:
    """Center-fed linear dipole in free space (port of tools/sanity_dipole.py)."""
    srv = _load_solver()
    ContinuousStructure, openEMS = srv["ContinuousStructure"], srv["openEMS"]
    if length_mm is None:
        length_mm = default_dipole_length(freq_ghz)
    f0 = freq_ghz * 1e9
    f_start, f_stop, fc = dipole_sweep_bounds(freq_ghz)
    R = float(wire_radius_mm)
    L = float(length_mm)
    GAP = 2.0
    y_half = max(25.0, R + 12.5)  # NF2FF box (±(y_half-10)) clears the rod by one cell

    run_dir = common.new_run_dir(run_tag)
    print(f"[antennaai] Dipole FDTD @ {freq_ghz} GHz — L={L} mm, r={R} mm")

    nrts = 12000 if not fast_mode else 6000
    FDTD = openEMS(NrTS=nrts, EndCriteria=1e-3)
    FDTD.SetGaussExcite(f0, fc)
    FDTD.SetBoundaryCond(["MUR"] * 6)
    CSX = ContinuousStructure()
    FDTD.SetCSX(CSX)
    grid = CSX.GetGrid()
    grid.SetDeltaUnit(1e-3)

    ext, step = dipole_grid_params(L)
    grid.AddLine("x", np.arange(-50, 50.1, 2.5))
    grid.AddLine("y", np.arange(-y_half, y_half + 0.1, 2.5))
    grid.AddLine("z", np.arange(-ext, ext + 0.1, step))
    grid.AddLine("x", [-R, R])
    grid.AddLine("z", [-L / 2, -GAP / 2, GAP / 2, L / 2])
    grid.SmoothMeshLines("all", 1.4)

    met = CSX.AddMetal("dipole")
    met.AddBox([-R, -R, GAP / 2], [R, R, L / 2])
    met.AddBox([-R, -R, -L / 2], [R, R, -GAP / 2])

    port = FDTD.AddLumpedPort(1, 50.0, [-R, -R, -GAP / 2], [R, R, GAP / 2],
                              "z", excite=True)
    nf2ff = common.nf2ff_box_from_grid(FDTD, grid, x_margin=6, y_margin=4, z_margin=6)
    CSX.Write2XML(str(run_dir / "antenna.xml"))

    common.run_fdtd(FDTD, run_dir, nrts)

    f_eval = np.linspace(f_start, f_stop, 101)
    port.CalcPort(str(run_dir), f_eval)
    s11 = common.s11_db_from_port(port)
    idx_res = int(np.argmin(s11))
    zin = port.uf_tot / port.if_tot
    gain = common.realized_gain_dbi(nf2ff, run_dir, float(f_eval[idx_res]),
                                    port.uf_ref[idx_res] / port.uf_inc[idx_res])

    common.plot_s11(f_eval / 1e9, s11, run_dir / "s11.png",
                    f"Dipole S11 — L={L} mm")
    pattern_path = None
    try:
        theta, cut_db = common.pattern_cut_db(nf2ff, run_dir, float(f_eval[idx_res]),
                                              phi_deg=90.0)
        common.plot_pattern(theta, cut_db, run_dir / "pattern.png",
                            f"E-plane @ {f_eval[idx_res] / 1e9:.2f} GHz")
        pattern_path = str(run_dir / "pattern.png")
    except Exception as exc:
        print(f"[antennaai] pattern warning: {exc}")

    i0 = int(np.argmin(np.abs(f_eval - f0)))
    metrics = {
        "antenna_type": "dipole",
        "run_dir": str(run_dir),
        "parameters": {"freq_ghz": freq_ghz, "length_mm": L,
                       "wire_radius_mm": R},
        "min_s11_dB": round(float(s11[idx_res]), 2),
        "resonance_ghz": round(float(f_eval[idx_res] / 1e9), 3),
        "s11_at_f0_dB": round(float(s11[i0]), 2),
        "zin_at_f0": {"re": round(float(zin[i0].real), 1), "im": round(float(zin[i0].imag), 1)},
        "bandwidth_10db_mhz": round(common.bandwidth_10db_mhz(f_eval, s11, idx_res), 1),
        "realized_gain_dBi": round(gain, 2),
        "plots": {"s11": str(run_dir / "s11.png"), "pattern": pattern_path},
    }
    common.write_metrics(run_dir, metrics)
    metrics = common.finalize_run(metrics)
    print(f"[antennaai] Done — S11={metrics['min_s11_dB']} dB @ {metrics['resonance_ghz']} GHz, "
          f"gain={metrics['realized_gain_dBi']} dBi")
    return metrics


def simulate_vivaldi(stub_R=12.0, cross_offset=15.0, cavity_y=None,
                     freq_start_ghz=1.0, freq_stop_ghz=3.0, fast_mode=False,
                     run_tag="vivaldi") -> dict:
    """Tapered-slot Vivaldi on 180x200 mm RT5880-style board (port of RF_Agent.py geometry)."""
    srv = _load_solver()
    ContinuousStructure, openEMS = srv["ContinuousStructure"], srv["openEMS"]
    sub_er = 2.2
    sub_tanD = 0.0009
    feed_W = 4.6
    ws, ls, hs = 180.0, 200.0, 1.5
    xr, yr, r2 = 87.0, 180.0, 8.0
    slot_open_W = 1.2
    taper_rate = np.log(xr / (slot_open_W / 2)) / yr

    taper_start = ls / 2 - yr
    if cavity_y is None:
        cavity_y = taper_start - 10
    cross_y = cavity_y + cross_offset
    feed_offset = 40.0

    f_start = freq_start_ghz * 1e9
    f_stop = freq_stop_ghz * 1e9
    f0 = (f_start + f_stop) / 2
    fc = (f_stop - f_start) / 2
    # substrate loss must scale with the actual band (it was hardwired at 2 GHz)
    sub_kappa = sub_tanD * 2 * np.pi * f0 * srv["EPS0"] * sub_er
    lam_min = C_VAC / f_stop * 1e3
    margin = (C_VAC / f_start * 1e3) / 4

    run_dir = common.new_run_dir(run_tag)
    print(f"[antennaai] Vivaldi FDTD — stub_R={stub_R} offset={cross_offset} cavity_y={cavity_y}")

    nrts = 100000 if not fast_mode else 60000
    FDTD = openEMS(NrTS=nrts, EndCriteria=1e-5)
    FDTD.SetGaussExcite(f0, fc)
    FDTD.SetBoundaryCond(["PML_8"] * 6)
    CSX = ContinuousStructure()
    FDTD.SetCSX(CSX)
    mesh = CSX.GetGrid()
    mesh.SetDeltaUnit(1e-3)

    mesh.AddLine("x", [-(ws + 2 * margin) / 2, (ws + 2 * margin) / 2,
                       -r2, r2, -slot_open_W / 2, slot_open_W / 2, 0, feed_offset])
    mesh.AddLine("y", [-(ls + 2 * margin) / 2, (ls + 2 * margin) / 2,
                       -ls / 2, cavity_y - r2, cavity_y + r2, taper_start, cross_y, ls / 2])
    mesh.AddLine("z", [-(60 + 2 * margin) / 2, (60 + 2 * margin) / 2, 0, hs])

    substrate = CSX.AddMaterial("Substrate", epsilon=sub_er, kappa=sub_kappa)
    substrate.AddBox(priority=0, start=[-ws / 2, -ls / 2, 0], stop=[ws / 2, ls / 2, hs])

    gnd_back = CSX.AddMetal("GND_Back")
    gnd_back.AddBox(priority=10, start=[-ws / 2, -ls / 2, 0], stop=[ws / 2, cavity_y - r2, 0])
    gnd_L = CSX.AddMetal("GND_L")
    gnd_L.AddBox(priority=10, start=[-ws / 2, cavity_y - r2, 0], stop=[-r2, cavity_y + r2, 0])
    gnd_L.AddBox(priority=10, start=[-ws / 2, cavity_y + r2, 0], stop=[-slot_open_W / 2, taper_start, 0])
    gnd_R = CSX.AddMetal("GND_R")
    gnd_R.AddBox(priority=10, start=[r2, cavity_y - r2, 0], stop=[ws / 2, cavity_y + r2, 0])
    gnd_R.AddBox(priority=10, start=[slot_open_W / 2, cavity_y + r2, 0], stop=[ws / 2, taper_start, 0])
    FDTD.AddEdges2Grid([gnd_back, gnd_L, gnd_R], "xy")

    left_arm = CSX.AddMetal("Left_Arm")
    right_arm = CSX.AddMetal("Right_Arm")
    for i in range(150):
        y1 = taper_start + (i / 150) * yr
        y2 = taper_start + ((i + 1) / 150) * yr
        y_norm = ((y1 + y2) / 2 - taper_start) / yr
        slot_half = min((slot_open_W / 2) * np.exp(taper_rate * y_norm * yr), xr - 0.5)
        left_arm.AddBox(priority=10, start=[-ws / 2, y1, 0], stop=[-slot_half, y2, 0])
        right_arm.AddBox(priority=10, start=[slot_half, y1, 0], stop=[ws / 2, y2, 0])

    feed_trace = CSX.AddMetal("Feed_Trace")
    feed_trace.AddBox(priority=10, start=[feed_offset - feed_W / 2, -ls / 2, hs],
                      stop=[feed_offset + feed_W / 2, cross_y + feed_W / 2, hs])
    feed_trace.AddBox(priority=10, start=[feed_offset + feed_W / 2, cross_y - feed_W / 2, hs],
                      stop=[0, cross_y + feed_W / 2, hs])
    FDTD.AddEdges2Grid([feed_trace], "xy", metal_edge_res=lam_min / 20)

    angles = np.linspace(np.pi - np.radians(90) / 2, np.pi + np.radians(90) / 2, 15)
    pts_x = np.array([0] + [stub_R * np.cos(a) for a in angles])
    pts_y = np.array([0] + [stub_R * np.sin(a) for a in angles]) + cross_y
    stub = CSX.AddMetal("Radial_Stub")
    stub.AddPolygon([pts_x, pts_y], "z", hs, priority=10)
    FDTD.AddEdges2Grid([stub], "xy")

    port = FDTD.AddLumpedPort(1, 50,
                              [feed_offset - feed_W / 2, -ls / 2, 0],
                              [feed_offset + feed_W / 2, -ls / 2 + 2.0, hs],
                              "z", excite=True, priority=5, edges2grid="xy")
    mesh.SmoothMeshLines("all", lam_min / 20, 1.4)
    nf2ff = common.nf2ff_box_from_grid(FDTD, mesh)
    CSX.Write2XML(str(run_dir / "antenna.xml"))

    common.run_fdtd(FDTD, run_dir, nrts)

    f_eval = np.linspace(f_start, f_stop, 51)
    port.CalcPort(str(run_dir), f_eval)
    s11 = common.s11_db_from_port(port)
    worst_s11 = float(np.max(s11))
    idx_best = int(np.argmin(s11))

    f_mid = (f_start + f_stop) / 2
    # Realized gain: full-sphere NF2FF max (same helper as patch/dipole). The
    # old single-point read at theta=90 could miss the broadside main beam.
    idx_mid = int(np.argmin(np.abs(f_eval - f_mid)))
    gamma_mid = port.uf_ref[idx_mid] / port.uf_inc[idx_mid]
    realized_gain = common.realized_gain_dbi(nf2ff, str(run_dir), f_mid, gamma_mid,
                                             center=[0, 0, hs * 1e-3])

    common.plot_s11(f_eval / 1e9, s11, run_dir / "s11.png",
                    f"Vivaldi S11 (stub_R={stub_R}, offset={cross_offset})")

    metrics = {
        "antenna_type": "vivaldi",
        "run_dir": str(run_dir),
        "parameters": {"stub_R_mm": stub_R, "cross_offset_mm": cross_offset,
                       "cavity_y_mm": cavity_y, "freq_start_ghz": freq_start_ghz,
                       "freq_stop_ghz": freq_stop_ghz},
        "best_s11_dB": round(float(s11[idx_best]), 2),
        "best_s11_freq_ghz": round(float(f_eval[idx_best] / 1e9), 3),
        "worst_s11_dB": round(worst_s11, 2),
        "realized_gain_dBi_midband": round(realized_gain, 2),
        "plots": {"s11": str(run_dir / "s11.png")},
    }
    common.write_metrics(run_dir, metrics)
    metrics = common.finalize_run(metrics)
    print(f"[antennaai] Done — best S11={metrics['best_s11_dB']} dB, "
          f"gain={metrics['realized_gain_dBi_midband']} dBi")
    return metrics


def simulate_horn(freq_ghz=24.0, aperture_W=60.0, aperture_H=45.0,
                  flare_length=50.0, fast_mode=False, run_tag="horn") -> dict:
    """Pyramidal horn fed by WR-42 waveguide (port of Horn_24GHz_20dBi.py)."""
    srv = _load_solver()
    ContinuousStructure, openEMS = srv["ContinuousStructure"], srv["openEMS"]
    a, b = 10.668, 4.318
    L_wg = 15.0
    t = 2.0
    A_ap = max(aperture_W, a + 2)
    B_ap = max(aperture_H, b + 2)
    L_flare = max(flare_length, 20.0)
    margin = 10.0
    mesh_res = 0.5

    f0 = freq_ghz * 1e9
    fc = min(6.0e9, f0 * 0.25)

    # hard physics ceiling: G = 4*pi*A_eff/lambda^2, efficiency ~0.5 —
    # reported in metrics as evidence; a sub-wavelength horn is meaningless
    g_cap_dbi = float(10 * np.log10(4 * np.pi * 0.5 * (A_ap * B_ap * 1e-6) / ((C_VAC / f0 * 1e-3) ** 2)))
    if g_cap_dbi < 10.0:
        raise ValueError(
            f"aperture {A_ap}x{B_ap} mm at {freq_ghz} GHz caps at "
            f"~{g_cap_dbi:.0f} dBi; enlarge aperture_W/H or pick a higher frequency")

    run_dir = common.new_run_dir(run_tag)
    print(f"[antennaai] Horn FDTD @ {freq_ghz} GHz — aperture {A_ap}x{B_ap} mm, flare {L_flare} mm")

    SimBox_X = A_ap + 2 * t + 2 * margin
    SimBox_Y = B_ap + 2 * t + 2 * margin
    SimBox_Z = L_wg + L_flare + 2 * margin

    nrts = 80000 if not fast_mode else 40000
    FDTD = openEMS(NrTS=nrts, EndCriteria=1e-4)
    FDTD.SetGaussExcite(f0, fc)
    FDTD.SetBoundaryCond(["PML_8"] * 6)
    CSX = ContinuousStructure()
    FDTD.SetCSX(CSX)
    mesh = CSX.GetGrid()
    mesh.SetDeltaUnit(1e-3)

    mesh.AddLine("x", [-SimBox_X / 2, SimBox_X / 2, -a / 2, a / 2, -A_ap / 2, A_ap / 2])
    mesh.AddLine("y", [-SimBox_Y / 2, SimBox_Y / 2, -b / 2, b / 2, -B_ap / 2, B_ap / 2])
    mesh.AddLine("z", [-L_wg - margin, -L_wg, 0, L_flare, L_flare + margin])

    horn_metal = CSX.AddMetal("Horn_Metal")
    horn_metal.AddBox(priority=10, start=[-a / 2 - t, -b / 2 - t, -L_wg - margin],
                      stop=[a / 2 + t, -b / 2, 0])
    horn_metal.AddBox(priority=10, start=[-a / 2 - t, b / 2, -L_wg - margin],
                      stop=[a / 2 + t, b / 2 + t, 0])
    horn_metal.AddBox(priority=10, start=[-a / 2 - t, -b / 2, -L_wg - margin],
                      stop=[-a / 2, b / 2, 0])
    horn_metal.AddBox(priority=10, start=[a / 2, -b / 2, -L_wg - margin],
                      stop=[a / 2 + t, b / 2, 0])

    N_steps = max(20, int(L_flare / mesh_res))
    for i in range(N_steps):
        z1 = i * mesh_res
        z2 = (i + 1) * mesh_res
        ai = a + (A_ap - a) * (i / N_steps)
        bi = b + (B_ap - b) * (i / N_steps)
        horn_metal.AddBox(priority=10, start=[-ai / 2 - t, -bi / 2 - t, z1],
                          stop=[ai / 2 + t, -bi / 2, z2])
        horn_metal.AddBox(priority=10, start=[-ai / 2 - t, bi / 2, z1],
                          stop=[ai / 2 + t, bi / 2 + t, z2])
        horn_metal.AddBox(priority=10, start=[-ai / 2 - t, -bi / 2, z1],
                          stop=[-ai / 2, bi / 2, z2])
        horn_metal.AddBox(priority=10, start=[ai / 2, -bi / 2, z1],
                          stop=[ai / 2 + t, bi / 2, z2])

    FDTD.AddEdges2Grid([horn_metal], "xyz")

    port = FDTD.AddRectWaveGuidePort(1, [-a / 2, -b / 2, -L_wg - 5.0],
                                     [a / 2, b / 2, -L_wg], "z", a, b, "TE10",
                                     excite=True, priority=5)
    mesh.SmoothMeshLines("all", mesh_res, 1.4)
    # NF2FF box snapped to grid lines safely inside the PML (same helper as
    # patch/dipole/vivaldi). The bare CreateNF2FFBox() call had no name and no
    # box coordinates and crashed the horn's post-processing.
    nf2ff = common.nf2ff_box_from_grid(FDTD, mesh, x_margin=10, y_margin=10, z_margin=5)
    CSX.Write2XML(str(run_dir / "antenna.xml"))

    common.run_fdtd(FDTD, run_dir, nrts)

    f_eval = np.linspace(f0 - fc, f0 + fc, 201)
    port.CalcPort(str(run_dir), f_eval)
    s11 = common.s11_db_from_port(port)
    idx_f0 = int(np.argmin(np.abs(f_eval - f0)))

    # Realized gain: full-sphere NF2FF max (same helper as patch/dipole). The
    # old single-point read at theta=90 hit the horn's side lobe; the main beam
    # is broadside (theta~0, along the flare axis).
    gamma_f0 = port.uf_ref[idx_f0] / port.uf_inc[idx_f0]
    realized_gain = common.realized_gain_dbi(nf2ff, str(run_dir), f0, gamma_f0,
                                             center=[0, 0, L_flare / 2])

    common.plot_s11(f_eval / 1e9, s11, run_dir / "s11.png",
                    f"Horn S11 @ {freq_ghz} GHz ({A_ap}x{B_ap} mm)")
    pattern_path = None
    try:
        theta, cut_db = common.pattern_cut_db(nf2ff, run_dir, f0, phi_deg=0.0,
                                              center=[0, 0, L_flare / 2])
        common.plot_pattern(theta, cut_db, run_dir / "pattern.png",
                            f"Horn Pattern @ {freq_ghz} GHz")
        pattern_path = str(run_dir / "pattern.png")
    except Exception as exc:
        print(f"[antennaai] pattern warning: {exc}")

    metrics = {
        "antenna_type": "horn",
        "run_dir": str(run_dir),
        "parameters": {"freq_ghz": freq_ghz, "aperture_W_mm": A_ap,
                       "aperture_H_mm": B_ap,
                       "flare_length_mm": L_flare,
                       "waveguide": "WR-42"},
        "gain_ceiling_dBi": round(g_cap_dbi, 1),
        "s11_at_f0_dB": round(float(s11[idx_f0]), 2),
        "min_s11_dB": round(float(np.min(s11)), 2),
        "realized_gain_dBi": round(realized_gain, 2),
        "plots": {"s11": str(run_dir / "s11.png"), "pattern": pattern_path},
    }
    common.write_metrics(run_dir, metrics)
    metrics = common.finalize_run(metrics)
    print(f"[antennaai] Done — S11={metrics['s11_at_f0_dB']} dB, gain={metrics['realized_gain_dBi']} dBi")
    return metrics


SIMULATORS = {
    "patch": simulate_patch,
    "dipole": simulate_dipole,
    "vivaldi": simulate_vivaldi,
    "horn": simulate_horn,
}
