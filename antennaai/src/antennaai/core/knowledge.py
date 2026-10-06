"""Knowledge from prior simulation campaigns + live scanner over the Sim/ archive.

CURATED: hand-distilled best results from the 2025-2026 campaigns (documented in
docs/PRIOR_RUNS.md). SCANNED: refreshed inventory of Sim/ produced at runtime.
The agent gets both as context; the runner treats CURATED presets as tunable
starting points, never as truth.
"""
import json
import re
from pathlib import Path

from .. import config
from .. import paths

# --- Curated starting points (best-known designs from prior runs) -------------
CURATED = {
    "vivaldi_2to6_golden": {
        "antenna_type": "vivaldi",
        "source": "Sim/Vivaldi_2to6GHz_Golden.py ('THE WINNING PARAMETERS')",
        "notes": "FR-4 90x150x1.43 mm board, feed_W 2.75 mm; band swept 1.5-6.5 GHz",
        "params": {"stub_R": 6.0, "cross_offset": 6.0},
        "band_ghz": [1.5, 6.5],
    },
    "vivaldi_rt5880_gui": {
        "antenna_type": "vivaldi",
        "source": "Sim/AntennaAI_GUI/sim_engine.py (ported RF_Agent.py)",
        "notes": "180x200 mm RT5880 (er=2.2) board — the geometry implemented in core/antennas.simulate_vivaldi",
        "params": {"stub_R": 12.0, "cross_offset": 15.0},
        "band_ghz": [1.0, 3.0],
    },
    "patch_10p5ghz_aeris": {
        "antenna_type": "patch",
        "source": "Sim/patch_10p5GHz.py",
        "notes": "AERIS-10E element: 11.3x9.3 mm on RT5880 1.575 mm, f0=10.5 GHz",
        "params": {"freq_ghz": 10.5, "sub_er": 2.2, "sub_h": 1.575},
    },
    "patch_2p35ghz_usv_gcs": {
        "antenna_type": "patch",
        "source": "Sim/USV_Link/S11_MATCHED_PAIR_RESULTS.txt",
        "notes": "GCS panel element: W=41.0 L=27.75 inset 8.0 mm -> S11 -11.63 dB @2.35 GHz, array 10.51 dBi",
        "params": {"freq_ghz": 2.35, "sub_er": 2.55, "sub_h": 1.524},
    },
    "dipole_2p35ghz_usv": {
        "antenna_type": "dipole",
        "source": "Sim/USV_Link/DIPOLE_RESULTS.txt",
        "notes": "USV omni: L=52.62 mm -> S11 -14.22 dB @2.35 GHz (thin-wire theory: 0.47*lambda = 58.7 mm for thicker rods)",
        "params": {"freq_ghz": 2.35, "length_mm": 52.62},
    },
    "horn_24ghz_20dbi": {
        "antenna_type": "horn",
        "source": "Sim/Horn_24GHz_20dBi.py",
        "notes": "WR-42 feed, 60x45 mm aperture, 50 mm flare -> ~20 dBi class, 18-30 GHz sweep",
        "params": {"freq_ghz": 24.0, "aperture_W": 60.0, "aperture_H": 45.0,
                    "flare_length": 50.0},
    },
}

# Conventions distilled from the archive (injected into the agent system prompt).
CONVENTIONS = [
    "Mesh rule: resolution = lambda_min/20 in dielectric; add explicit lines at every metal edge; SmoothMeshLines ratio 1.4.",
    "Boundaries: PML_8 for radiating structures, MUR acceptable for small sanity sims.",
    "Excitation: Gaussian, fc ~ 0.5*bandwidth around f0; evaluate 201-801 points.",
    "EndCriteria 1e-4 (fast) to 1e-6 (production); NrTS 50k-150k typical on this 32-thread PC (~19-96 MC/s observed).",
    "Targets used across campaigns: S11 <= -10 dB, VSWR < 2, realized gain = directivity*(1-|S11|^2).",
    "Every run writes metrics.json + s11.png (+ pattern.png when available) in its run dir.",
]


def scan_archive(max_entries: int = 400) -> dict:
    """Inventory the Sim/ archive: scripts and result folders by antenna family."""
    root = config.SIM_ARCHIVE
    families = {
        "vivaldi": re.compile(r"vivaldi|uwb|tapered", re.I),
        "patch": re.compile(r"patch|microstrip|aeris", re.I),
        "horn": re.compile(r"horn", re.I),
        "array": re.compile(r"array|phased|aeris10e", re.I),
        "waveguide": re.compile(r"slot|waveguide|wg", re.I),
        "dipole_collinear": re.compile(r"dipole|collinear|jpole|315|usv", re.I),
    }
    scripts: dict = {}
    runs: dict = {}
    if not root.exists():
        return {"available": False, "root": str(root), "scripts": {}, "runs": {}}
    try:
        entries = list(root.iterdir())
    except OSError as exc:
        return {"available": False, "root": str(root), "error": str(exc),
                "scripts": {}, "runs": {}}
    for p in sorted(entries):
        fam = next((name for name, rx in families.items() if rx.search(p.name)), None)
        if p.is_file() and p.suffix == ".py" and fam:
            scripts.setdefault(fam, []).append(p.name)
        elif p.is_dir() and not p.name.startswith(("_", ".")) and fam:
            plots = [q.name for q in p.glob("*.png")][:3]
            has_h5 = any(p.glob("*.h5"))
            runs.setdefault(fam, []).append(
                {"name": p.name, "plots": plots, "raw_data": has_h5})
    return {
        "available": True,
        "root": str(root),
        "scripts": {k: v[:30] for k, v in scripts.items()},
        "runs": {k: v[:40] for k, v in runs.items()},
    }


def load_local_results() -> list:
    """Metrics from runs already produced in workspace/runs (learning loop input)."""
    out = []
    root = paths.data_root() / "workspace" / "runs"
    if not root.exists():
        return out
    for mj in sorted(root.glob("*/metrics.json")):
        try:
            out.append(json.loads(mj.read_text(encoding="utf-8")))
        except (json.JSONDecodeError, OSError):
            continue
    return out[-20:]


def knowledge_context() -> str:
    """Text injected into the agent system prompt."""
    lines = ["== Curated starting points from prior campaigns =="]
    for name, k in CURATED.items():
        lines.append(f"- {name}: {k['antenna_type']} {json.dumps(k['params'])} — {k['notes']} (source: {k['source']})")
    lines.append("")
    lines.append("== Measured + hardware context ==")
    lines.append("- USV/GCS S-band 2.35 GHz COFDM link: GCS patch S11 -11.63 dB, 4x2 dual-slant panel ~14.8 dBi; USV dipole L=52.62 mm S11 -14.22 dB; 4-el collinear ~7.8 dBi; +6.2 dB margin @1 km (NSTL proposal, 80 Mbps)")
    lines.append("- 315 MHz J-pole: stub 266.48 mm, tap 0.18 -> S11 -11.16 dB, Z=82-j20 (measured sweep in takeout/rf-corpus)")
    lines.append("- 24 GHz WR-42 horn for CW Doppler radar: acceptance S11 <= -15 dB (anechoic SOP in takeout/rf-corpus)")
    lines.append("")
    lines.append("== Conventions used across all prior successful runs ==")
    lines.extend(f"- {c}" for c in CONVENTIONS)
    lines.append("")
    inv = scan_archive()
    if inv.get("available"):
        lines.append(f"== Archive inventory ({inv['root']}) ==")
        for fam, sc in inv["scripts"].items():
            lines.append(f"- {fam}: {len(sc)} scripts, e.g. {', '.join(sc[:3])}")
        for fam, rr in inv["runs"].items():
            plotted = sum(1 for r in rr if r["plots"])
            lines.append(f"- {fam}: {len(rr)} result folders ({plotted} with plots)")
    else:
        lines.append("== Archive inventory unavailable ==")
    local = load_local_results()
    if local:
        lines.append("")
        lines.append("== Runs already done in this workspace ==")
        for m in local[-10:]:
            p = m.get("parameters", {})
            lines.append(f"- {m.get('run_dir', '?')}: {m.get('antenna_type')} "
                         f"res={m.get('resonance_ghz', '?')} GHz "
                         f"S11={m.get('min_s11_dB', m.get('best_s11_dB', '?'))} dB "
                         f"gain={m.get('realized_gain_dBi', m.get('realized_gain_dBi_midband', '?'))} dBi "
                         f"params={json.dumps(p)}")
    return "\n".join(lines)
