"""Shared simulation helpers: run dirs, FDTD execution, plots, NF2FF gain.

Only this module (and the antenna builders) are allowed to import CSXCAD/openEMS.
Everything above them goes through antennaai.core.runner.
"""
import json

import time
import re
import unicodedata
from datetime import datetime
from pathlib import Path

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from .. import config
from .. import paths


_TAG_BAD_RX = re.compile(r"[^A-Za-z0-9._-]")


def new_run_dir(tag: str) -> Path:
    root = config.ensure_runs_root()
    tag = unicodedata.normalize("NFKC", str(tag))
    tag = _TAG_BAD_RX.sub("_", tag).strip("._") or "run"  # no '/', '..', '\\' escapes
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = root / f"{tag}_{ts}"
    suffix = 2
    while path.exists():  # same-second collision (parallel runs) -> unique dir
        path = root / f"{tag}_{ts}_{suffix}"
        suffix += 1
    path.mkdir(parents=True, exist_ok=True)
    return path


def append_log(log_path: Path, text: str) -> None:
    try:
        with open(log_path, "a", encoding="utf-8") as lf:
            lf.write(text)
            if not text.endswith("\n"):
                lf.write("\n")
    except OSError:
        pass


def run_fdtd(FDTD, sim_path, nrts: int, cleanup: bool = False) -> None:
    """Run the FDTD solver synchronously.

    Deliberately minimal: no watcher threads and no file churn inside the run
    dir while the solver executes (a polling thread rewriting a log here made
    the compiled Run() call hang with runaway memory on this machine — see
    docs/STATUS.md). Run dirs are unique per timestamp, so cleanup stays off.
    """
    log_path = Path(sim_path) / "openems_live.log"
    append_log(log_path, f"Starting FDTD — {nrts} timesteps, path={sim_path}")
    t0 = time.time()
    FDTD.Run(str(sim_path), cleanup=cleanup, numThreads=config.THREADS)
    append_log(log_path, f"=== FDTD Complete in {time.time() - t0:.1f}s ===")


def nf2ff_box_snapped(FDTD, grid, x_range, y_range, z_range):
    """NF2FF box snapped outward to grid lines around a target air box.

    x/y/z_range are (min, max) targets in mm; each wall snaps to the nearest
    grid line at-or-outside the target so the box fully contains the antenna
    with air margin (a box cutting metal/near-field skews directivity).
    """
    def snap(axis, lo, hi):
        lines = np.asarray(sorted(grid.GetLines(axis)))
        i_lo = int(np.searchsorted(lines, lo, side="right")) - 1
        i_hi = int(np.searchsorted(lines, hi))
        if i_lo < 0 or i_hi >= len(lines) or lines[i_hi] <= lines[i_lo]:
            raise RuntimeError(f"Grid too small for NF2FF box on axis {axis}")
        return float(lines[i_lo]), float(lines[i_hi])

    x0, x1 = snap("x", *x_range)
    y0, y1 = snap("y", *y_range)
    z0, z1 = snap("z", *z_range)
    return FDTD.CreateNF2FFBox("nf2ff", [x0, y0, z0], [x1, y1, z1])


def nf2ff_box_from_grid(FDTD, grid, x_margin=10, y_margin=10, z_margin=5):
    """NF2FF box on explicit grid coordinates, safely inside the PML."""
    ax = sorted(grid.GetLines("x"))
    ay = sorted(grid.GetLines("y"))
    az = sorted(grid.GetLines("z"))
    if len(ax) < x_margin * 2 + 2 or len(ay) < y_margin * 2 + 2 or len(az) < z_margin * 2 + 2:
        raise RuntimeError(
            f"Mesh too coarse for NF2FF ({len(ax)} x {len(ay)} x {len(az)} lines). Need denser grid."
        )
    start = [ax[x_margin], ay[y_margin], az[z_margin]]
    stop = [ax[-x_margin - 1], ay[-y_margin - 1], az[-z_margin - 1]]
    return FDTD.CreateNF2FFBox("nf2ff", start, stop)


def s11_db_from_port(port) -> np.ndarray:
    """S11 in dB from the port's reflected/incident waves, NaN-safe.

    Guards against uf_inc == 0 (e.g. below waveguide cutoff) where the naive
    ratio is 0/0 -> NaN and log10(NaN) would poison the whole curve.
    """
    uf_ref = np.asarray(port.uf_ref, dtype=complex)
    uf_inc = np.asarray(port.uf_inc, dtype=complex)
    ratio = np.zeros(uf_ref.shape, dtype=float)
    valid = np.abs(uf_inc) > 1e-30
    ratio[valid] = np.abs(uf_ref[valid] / uf_inc[valid])
    return 20 * np.log10(ratio + 1e-20)


def bandwidth_10db_mhz(freqs_hz: np.ndarray, s11: np.ndarray, res_idx: int) -> float:
    """Contiguous -10 dB bandwidth around the resonance index, in MHz."""
    mask = s11 <= -10.0
    lo = res_idx
    while lo > 0 and mask[lo - 1]:
        lo -= 1
    hi = res_idx
    while hi < len(mask) - 1 and mask[hi + 1]:
        hi += 1
    return float((freqs_hz[hi] - freqs_hz[lo]) / 1e6)


def vswr_from_gamma(gamma) -> float:
    g = abs(gamma)
    if g >= 1.0:
        return 99.0
    return float((1 + g) / (1 - g))


def realized_gain_dbi(nf2ff, sim_path, f_hz: float, gamma: complex,
                      center=None) -> float:
    """Realized gain at f_hz from the NF2FF box, mismatch-corrected."""
    mismatch = float(1 - abs(gamma) ** 2)
    try:
        theta = np.arange(-180, 181, 4.0)
        phi = np.arange(0, 181, 4.0)
        res = nf2ff.CalcNF2FF(str(sim_path), f_hz, theta, phi,
                              center=center or [0, 0, 0], read_cached=False)
        dmax = float(np.max(res.Dmax))
    except Exception as exc:
        print(f"[antennaai] NF2FF warning: {exc}")
        return 0.0
    return max(0.0, float(10 * np.log10(dmax * mismatch + 1e-12)))


def plot_s11(freqs_ghz, s11, out_path: Path, title: str) -> None:
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.plot(freqs_ghz, s11, "b-", linewidth=1.5)
    ax.axhline(-10, color="r", linestyle="--", alpha=0.5, label="-10 dB")
    ax.set_xlabel("Frequency (GHz)")
    ax.set_ylabel("S11 (dB)")
    ax.set_title(title)
    ax.grid(True, alpha=0.3)
    ax.legend()
    fig.tight_layout()
    fig.savefig(out_path, dpi=120)
    plt.close(fig)


def plot_pattern(theta, gain_db, out_path: Path, title: str) -> None:
    fig, ax = plt.subplots(figsize=(6, 6), subplot_kw={"projection": "polar"})
    ax.plot(np.deg2rad(theta), gain_db, "b-", linewidth=1.5)
    ax.set_title(title, pad=20)
    fig.tight_layout()
    fig.savefig(out_path, dpi=120)
    plt.close(fig)


def pattern_cut_db(nf2ff, sim_path, f_hz: float, phi_deg: float = 0.0,
                   center=None):
    """Normalized E-plane cut (dB, peak=0) plus the theta axis."""
    theta = np.arange(0, 181, 2.0)
    res = nf2ff.CalcNF2FF(str(sim_path), f_hz, theta, [float(phi_deg)],
                          center=center or [0, 0, 0], read_cached=False)
    e = np.asarray(res.E_norm)
    # shape varies with binding version: (nfreq, ntheta, nphi[, nr]) or (ntheta, nphi)
    if e.ndim >= 3:
        e = e[0, :, 0]
    else:
        e = e[:, 0]
    e = np.abs(e)
    e_db = 20 * np.log10(e / (np.max(e) + 1e-20) + 1e-20)
    return theta, e_db


def write_metrics(run_dir: Path, metrics: dict) -> Path:
    out = Path(run_dir) / "metrics.json"
    out.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    return out


ARTIFACT_FILES = ("metrics.json", "antenna.xml", "openems_live.log")


def finalize_run(metrics: dict, publish_dir=None) -> dict:
    """Publish small artifacts to the publish dir; raw data stays in local scratch.

    Copies metrics.json / plots / antenna.xml / log into the publish dir
    (explicit publish_dir argument, else config.PUBLISH_DIR_OVERRIDE, else
    <data_root>/workspace/runs) and points metrics['run_dir'] there. The
    multi-GB raw FDTD output stays in LOCAL_RUNS_ROOT (disposable; see AGENTS.md).
    """
    import shutil

    run_dir = Path(metrics["run_dir"])
    dest_root = Path(publish_dir or getattr(config, "PUBLISH_DIR_OVERRIDE", None) or (paths.data_root() / "workspace" / "runs"))
    dest = dest_root / run_dir.name
    dest.mkdir(parents=True, exist_ok=True)
    for fn in ARTIFACT_FILES:
        src = run_dir / fn
        if src.exists():
            shutil.copy2(src, dest / fn)
    plots = metrics.get("plots") or {}
    new_plots = {}
    for key, p in plots.items():
        if p and Path(p).exists():
            shutil.copy2(p, dest / Path(p).name)
            new_plots[key] = str(dest / Path(p).name)
        else:
            new_plots[key] = p
    metrics["plots"] = new_plots
    metrics["raw_data_dir"] = str(run_dir)
    metrics["run_dir"] = str(dest)
    write_metrics(dest, metrics)
    return metrics
