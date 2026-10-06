"""A design is one antenna project: parameters, a target, and its simulation history.

The on-disk shape (mirrors a Fanout board directory):

    <designs_root>/<Name>/
        design.json          the whole editable state
        history/*.json       per-turn snapshots (undo)
        preview/design.svg   rendered view of the current build
        runs/<tag>_<ts>/     published artifacts of one simulation
"""

from __future__ import annotations

import json
import re
import shutil
import time
from dataclasses import dataclass
from pathlib import Path


class DesignError(ValueError):
    """Raised for anything the user (or model) did wrong with a design."""


DESIGN_JSON_VERSION = 1

# Safe directory names. Spaces and & are allowed; path tricks are not.
_SAFE_NAME = re.compile(r"[^A-Za-z0-9][A-Za-z0-9 ._&()-]*$")


def _slug(name: str) -> str:
    name = (name or "").strip()
    if not name:
        raise DesignError("design name cannot be empty")
    if len(name) > 80:
        raise DesignError("design name too long (max 80 characters)")
    if name in {".", ".."} or any(bad in name for bad in ("\\", "/", ":", "*", "?", '"', "<", ">", "|")):
        raise DesignError(f"unusable design name: {name!r}")
    return name


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _atomic_write_json(path: Path, payload: dict) -> None:
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


@dataclass
class Design:
    """One antenna design directory."""

    name: str
    dir: Path
    meta_path: Path
    meta: dict

    # -- state ---------------------------------------------------------------
    @property
    def type(self) -> str:
        return self.meta.get("type", "patch")

    @type.setter
    def type(self, value: str) -> None:
        self.meta["type"] = value

    @property
    def params(self) -> dict:
        return self.meta.setdefault("params", {})

    @property
    def target(self) -> dict:
        return self.meta.setdefault("target", {})

    @property
    def runs(self) -> list:
        return self.meta.setdefault("runs", [])

    @property
    def notes(self) -> list:
        return self.meta.setdefault("notes", [])

    # -- persistence ----------------------------------------------------------
    def save(self) -> None:
        self.meta["version"] = DESIGN_JSON_VERSION
        self.meta["name"] = self.name
        self.meta["modified"] = _now()
        _atomic_write_json(self.meta_path, self.meta)

    def snapshot(self, history_dir: Path | None = None) -> Path:
        """Copy the current design.json into history/ (per-turn undo)."""
        hdir = history_dir or (self.dir / "history")
        hdir.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        target = hdir / f"{stamp}.json"
        n = 1
        while target.exists():
            n += 1
            target = hdir / f"{stamp}-{n}.json"
        _atomic_write_json(target, self.meta)
        return target

    def restore_latest_snapshot(self) -> bool:
        hdir = self.dir / "history"
        if not hdir.is_dir():
            return False
        snaps = sorted(hdir.glob("*.json"))
        if not snaps:
            return False
        self.meta = json.loads(snaps[-1].read_text(encoding="utf-8"))
        self.save()
        return True

    # -- runs -----------------------------------------------------------------
    def run_dir(self, tag: str) -> Path:
        return self.dir / "runs" / tag

    def record_run(self, record: dict) -> None:
        self.runs.append(record)
        # keep the ledger bounded; the artifacts on disk stay
        if len(self.runs) > 200:
            self.meta["runs"] = self.runs[-200:]

    def find_run(self, tag: str) -> dict | None:
        for run in self.runs:
            if run.get("tag") == tag:
                return run
        return None

    def delete_run(self, tag: str) -> dict:
        run = self.find_run(tag)
        if run is None:
            raise DesignError(f"no run tagged {tag!r} in this design")
        self.meta["runs"] = [r for r in self.runs if r.get("tag") != tag]
        rdir = self.dir / "runs" / tag
        if rdir.is_dir():
            shutil.move(str(rdir), str(self.dir / "runs" / (".trash-" + tag)))
        return run

    def best_run(self, score_fn=None) -> dict | None:
        """Highest-scoring run by the standard score, or None."""
        scored = [(score_fn or default_score)(r) for r in self.runs]
        pairs = [(s, r) for s, r in zip(scored, self.runs) if s is not None]
        if not pairs:
            return None
        pairs.sort(key=lambda sr: sr[0], reverse=True)
        return pairs[0][1]

    # -- preview ----------------------------------------------------------------
    @property
    def preview_dir(self) -> Path:
        return self.dir / "preview"

    def bump_render_version(self) -> int:
        v = int(self.meta.get("render_version", 0)) + 1
        self.meta["render_version"] = v
        return v

    def summarize(self) -> str:
        t = self.target.get("freq_ghz")
        last = self.runs[-1] if self.runs else None
        bits = [f"{self.name} ({self.type})"]
        if self.params:
            bits.append("params: " + ", ".join(f"{k}={v}" for k, v in sorted(self.params.items())))
        if t:
            bits.append(f"target {t} GHz")
        if last:
            m = last.get("metrics", {})
            bits.append(
                "last run {tag}: S11 {s11} dB, gain {g} dBi".format(
                    tag=last.get("tag", "?"),
                    s11=m.get("s11_min_db"),
                    g=m.get("gain_dbih"),
                )
            )
        return "; ".join(bits)


_S11_KEYS = ("min_s11_dB", "best_s11_dB", "s11_min_db")
_GAIN_KEYS = ("realized_gain_dBi", "realized_gain_dBi_midband", "gain_dbih")


def default_score(run: dict) -> float | None:
    """Standard Antenna Studio score: realized gain minus shortfall penalty.

    For every dB the S11 minimum stays above -15 dB, subtract 2 dB from the
    gain. Runs without usable metrics score None.
    """
    m = run.get("metrics", {}) or {}
    gain = next((m[k] for k in _GAIN_KEYS if m.get(k) is not None), None)
    s11 = next((m[k] for k in _S11_KEYS if m.get(k) is not None), None)
    if gain is None or s11 is None:
        return None
    try:
        gain = float(gain)
        s11 = float(s11)
    except (TypeError, ValueError):
        return None
    penalty = 2.0 * max(0.0, s11 + 15.0)
    return gain - penalty


class DesignManager:
    """Creates, lists, opens, and (to trash) deletes designs."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / "_trash").mkdir(exist_ok=True)

    def _design_dir(self, name: str) -> Path:
        return self.root / _slug(name)

    def list_designs(self) -> list[str]:
        out = []
        for child in sorted(self.root.iterdir()):
            if child.is_dir() and not child.name.startswith(("_", ".")) and (child / "design.json").is_file():
                out.append(child.name)
        return out

    def exists(self, name: str) -> bool:
        return (self._design_dir(name) / "design.json").is_file()

    def create_blank(
        self,
        name: str,
        antenna_type: str = "patch",
        params: dict | None = None,
        target: dict | None = None,
        source: str = "manual",
    ) -> Design:
        ddir = self._design_dir(name)
        if (ddir / "design.json").is_file():
            raise DesignError(f"a design named {name!r} already exists")
        ddir.mkdir(parents=True, exist_ok=True)
        meta = {
            "version": DESIGN_JSON_VERSION,
            "name": name,
            "type": antenna_type,
            "params": dict(params or {}),
            "target": dict(target or {}),
            "runs": [],
            "notes": [],
            "created": _now(),
            "source": source,
        }
        design = Design(name=name, dir=ddir, meta_path=ddir / "design.json", meta=meta)
        design.save()
        return design

    def create_from_preset(self, name: str, preset: dict, source: str = "preset") -> Design:
        design = self.create_blank(
            name,
            antenna_type=preset.get("type", "patch"),
            params=dict(preset.get("params", {})),
            target=dict(preset.get("target", {})),
            source=source,
        )
        if preset.get("source"):
            design.notes.append(f"seeded from curated preset: {preset['source']}")
            design.save()
        return design

    def open(self, name: str) -> Design:
        ddir = self._design_dir(name)
        meta_path = ddir / "design.json"
        if not meta_path.is_file():
            raise DesignError(f"no design named {name!r} (existing: {', '.join(self.list_designs()) or 'none'})")
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise DesignError(f"design.json for {name!r} is corrupt: {exc}") from exc
        return Design(name=ddir.name, dir=ddir, meta_path=meta_path, meta=meta)

    def open_or_resolve(self, name: str) -> Design:
        """Open by exact name, else unique case-insensitive prefix match."""
        if self.exists(name):
            return self.open(name)
        lower = name.strip().lower()
        hits = [n for n in self.list_designs() if n.lower().startswith(lower)]
        if len(hits) == 1:
            return self.open(hits[0])
        if len(hits) > 1:
            raise DesignError(f"ambiguous design name {name!r}: {', '.join(hits)}")
        raise DesignError(f"no design named {name!r}")

    def delete_design(self, name: str) -> Path:
        ddir = self._design_dir(name)
        if not (ddir / "design.json").is_file():
            raise DesignError(f"no design named {name!r}")
        stamp = time.strftime("%Y%m%d-%H%M%S")
        target = self.root / "_trash" / f"{ddir.name}-{stamp}"
        shutil.move(str(ddir), str(target))
        return target

    def empty_trash(self) -> int:
        trash = self.root / "_trash"
        n = 0
        for child in trash.iterdir():
            if child.is_dir():
                shutil.rmtree(child, ignore_errors=True)
                n += 1
        return n
