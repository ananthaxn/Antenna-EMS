"""Render a design as the SVG drawing shown live in the web panel.

Deterministic, dependency-free: the same params always draw the same
picture. Every antenna family gets a real engineering-style view with
dimension annotations and a title block, so the panel shows the antenna
being *built* — change a parameter and the drawing changes with it.
"""

from __future__ import annotations

import html
import math
from pathlib import Path

from ..core.runner import PARAM_RANGES

PAPER = "#faf8f2"
INK = "#2b2b2b"
SOFT = "#8b8b83"
COPPER = "#b87333"
COPPER_DARK = "#8c5626"
FR4 = "#d8e8cf"
RT5880 = "#e8e2d4"
METAL = "#9aa3ab"
DIM = "#3465a4"
FEED = "#c0392b"
ACCENT = "#1a56a0"
C0 = 299_792_458.0

W, H = 980, 640


def _esc(s) -> str:
    return html.escape(str(s), quote=True)


def _svg_open() -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" '
        f'font-family="Consolas, Menlo, monospace">'
        f'<rect x="0" y="0" width="{W}" height="{H}" fill="{PAPER}"/>'
        + _grid()
    )


def _grid() -> str:
    out = []
    for x in range(20, W, 20):
        out.append(f'<line x1="{x}" y1="0" x2="{x}" y2="{H}" stroke="#e9e5da" stroke-width="1"/>')
    for y in range(20, H, 20):
        out.append(f'<line x1="0" y1="{y}" x2="{W}" y2="{y}" stroke="#e9e5da" stroke-width="1"/>')
    return "".join(out)


def _rect(x, y, w, h, fill, stroke=INK, sw=1.4, dash=None, rx=0, opacity=1.0):
    d = f' stroke-dasharray="{dash}"' if dash else ""
    return (
        f'<rect x="{x:.1f}" y="{y:.1f}" width="{max(w, 0.1):.1f}" height="{max(h, 0.1):.1f}" '
        f'fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d} rx="{rx}" opacity="{opacity}"/>'
    )


def _line(x1, y1, x2, y2, stroke=INK, sw=1.2, dash=None):
    d = f' stroke-dasharray="{dash}"' if dash else ""
    return f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{stroke}" stroke-width="{sw}"{d}/>'


def _text(x, y, s, size=12, fill=INK, anchor="start", bold=False, italic=False):
    weight = ' font-weight="bold"' if bold else ""
    style = ' font-style="italic"' if italic else ""
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" '
        f'text-anchor="{anchor}"{weight}{style}>{_esc(s)}</text>'
    )


def _arrow_head(x, y, direction, color=DIM, size=6):
    if direction == "left":
        return f'<path d="M {x:.1f} {y:.1f} l {size} {-size / 2:.1f} l 0 {size:.1f} z" fill="{color}"/>'
    if direction == "right":
        return f'<path d="M {x:.1f} {y:.1f} l {-size} {-size / 2:.1f} l 0 {size:.1f} z" fill="{color}"/>'
    if direction == "up":
        return f'<path d="M {x:.1f} {y:.1f} l {-size / 2:.1f} {size} l {size:.1f} 0 z" fill="{color}"/>'
    return f'<path d="M {x:.1f} {y:.1f} l {-size / 2:.1f} {-size} l {size:.1f} 0 z" fill="{color}"/>'


def _dim_h(x1, x2, y, label, color=DIM):
    out = [_line(x1, y, x2, y, color, 1.0), _arrow_head(x1, y, "right", color), _arrow_head(x2, y, "left", color)]
    for xx in (x1, x2):
        out.append(_line(xx, y - 4, xx, y + 4, color, 1.0))
    return "".join(out + [_text((x1 + x2) / 2, y - 5, label, 11, color, "middle")])


def _dim_v(y1, y2, x, label, color=DIM, label_side="left"):
    out = [_line(x, y1, x, y2, color, 1.0), _arrow_head(x, y1, "down", color), _arrow_head(x, y2, "up", color)]
    for yy in (y1, y2):
        out.append(_line(x - 4, yy, x + 4, yy, color, 1.0))
    if label_side == "right":
        return "".join(out + [_text(x + 6, (y1 + y2) / 2 + 4, label, 11, color, "start")])
    return "".join(out + [_text(x - 6, (y1 + y2) / 2 + 4, label, 11, color, "end")])


def _port_dot(x, y):
    return f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.4" fill="{FEED}"/>'


def _port_label(x, y, label="50 ohm feed", anchor="start"):
    return _text(x, y, label, 10, FEED, anchor, bold=True)


def _title_block(design, version: int) -> str:
    bx, by, bw, bh = W - 300, H - 148, 284, 132
    out = [
        _rect(bx, by, bw, bh, "#ffffff", INK, 1.2),
        _line(bx, by + 26, bx + bw, by + 26, INK, 1.2),
        _text(bx + 10, by + 18, "ANTENNA STUDIO", 13, INK, bold=True),
        _text(bx + bw - 10, by + 18, f"rev {version}", 11, SOFT, "end"),
        _text(bx + 10, by + 44, f"design: {design.name}", 11.5, INK),
    ]
    t = design.target.get("freq_ghz")
    out.append(_text(bx + 10, by + 62, f"type: {design.type}" + (f"   target: {t} GHz" if t else ""), 11.5, INK))
    params = design.params or {}
    keys = [k for k in (
        "freq_ghz", "patch_W", "patch_L", "sub_er", "sub_h",
        "length_mm", "wire_radius_mm", "aperture_W", "aperture_H",
        "flare_length", "stub_R", "cross_offset", "cavity_y",
        "freq_start_ghz", "freq_stop_ghz",
    ) if k in params][: 4]
    yy = by + 82
    if keys:
        for k in keys:
            out.append(_text(bx + 10, yy, f"{k} = {params[k]}", 10.5, SOFT))
            yy += 15
    else:
        out.append(_text(bx + 10, yy, "params: (builder defaults)", 10.5, SOFT, italic=True))
        yy += 15
    if design.runs:
        out.append(_text(bx + bw - 10, by + bh - 8, f"runs recorded: {len(design.runs)}",
                         10, SOFT, "end", italic=True))
    return "".join(out)


def _patch_dims(p: dict) -> dict:
    """The dimensions the patch builder would use (Bahl & Trivedi) when
    patch_W/patch_L are not set — the drawing must show what WILL be built."""
    sub_w = float(p.get("sub_W", 60)); sub_l = float(p.get("sub_L", 80))
    pw = p.get("patch_W"); pl = p.get("patch_L")
    er = float(p.get("sub_er", 2.2)); h = float(p.get("sub_h", 1.575))
    freq = float(p.get("freq_ghz", 0) or 0)
    if pw is None or pl is None:
        if freq:
            w = C0 / (2 * freq * 1e9) * math.sqrt(2 / (er + 1)) * 1e3
            e_eff = (er + 1) / 2 + ((er - 1) / 2) * (1 + 12 * h / w) ** -0.5
            dL = 0.412 * h * (e_eff + 0.3) * (w / h + 0.264) / ((e_eff - 0.258) * (w / h + 0.8))
            l_eff = C0 / (2 * freq * 1e9 * math.sqrt(e_eff)) * 1e3
            pw = pw if pw is not None else w
            pl = pl if pl is not None else (l_eff - 2 * dL)
        else:
            pw = pw if pw is not None else 0.49 * sub_w
            pl = pl if pl is not None else 0.33 * sub_l
    # the board grows around the patch if the defaults are too tight
    sub_w = max(sub_w, pw * 1.6); sub_l = max(sub_l, pl * 1.8)
    return {"sub_W": sub_w, "sub_L": sub_l, "patch_W": float(pw), "patch_L": float(pl),
            "sub_er": er, "sub_h": h, "freq_ghz": freq}


# ---------------------------------------------------------------- patch ----

def _draw_patch(p: dict) -> str:
    d = _patch_dims(p)
    sub_w, sub_l = d["sub_W"], d["sub_L"]
    pw, pl, er, h, freq = d["patch_W"], d["patch_L"], d["sub_er"], d["sub_h"], d["freq_ghz"]

    scale = 400.0 / (max(sub_w, sub_l) * 1.35)
    cx, cy = 310, 225
    sw, sl = sub_w * scale, sub_l * scale
    pw2, pl2 = pw * scale, pl * scale
    x0, y0 = cx - sw / 2, cy - sl / 2

    out = [_text(cx, y0 - 26, "PATCH  -  TOP VIEW", 13, INK, "middle", bold=True)]
    out.append(_rect(x0, y0, sw, sl, FR4, INK, 1.6))
    out.append(_rect(x0, y0 + sl - 6, sw, 6, METAL, INK, 0.8, dash="3,2"))
    out.append(_text(x0 + 6, y0 + sl - 11, "GND (below)", 9, SOFT))
    px, py = cx - pw2 / 2, cy - pl2 / 2
    out.append(_rect(px, py, pw2, pl2, COPPER, COPPER_DARK, 1.8))
    # inset notch cut into the patch top edge, feedline inside it
    notch_w = max(0.10 * pw2, 14)
    feed_len = 0.30 * pl2
    notch_depth = feed_len * 0.6
    out.append(_rect(cx - notch_w / 2, py, notch_w, notch_depth, PAPER, COPPER_DARK, 1.0))
    out.append(_rect(cx - 2.2, py, 4.4, notch_depth, COPPER, COPPER_DARK, 1.0))
    feed_y = y0 - 12
    out.append(_port_dot(cx, feed_y))
    out.append(_port_label(cx + 8, feed_y + 4))
    out.append(_line(cx, feed_y + 5, cx, py - 2, FEED, 1.2, dash="2,3"))
    # dimensions: W below the patch (the feed line owns the top), L left of
    # the patch, sub_W below the board, sub_L right of the board
    out.append(_dim_h(px, px + pw2, py + pl2 + 16, f"patch_W = {pw:.1f} mm"))
    out.append(_dim_v(py, py + pl2, px - 14, f"L = {pl:.1f} mm"))
    out.append(_dim_h(x0, x0 + sw, y0 + sl + 24, f"sub_W = {sub_w:g} mm"))
    out.append(_dim_v(y0, y0 + sl, x0 + sw + 16, f"sub_L = {sub_l:g} mm", label_side="right"))
    out.append(_text(x0, y0 + sl + 46, f"substrate er = {er:g}, h = {h:g} mm", 11, SOFT))

    # stackup (side view), clear of the top view
    sx, sy = 120, 478
    sscale = 300.0 / (max(sub_w, 1.0) * 1.15)
    ssw = sub_w * sscale
    sh = max(h * sscale * 6, 10)
    out.append(_text(sx, sy - 14, "STACKUP  -  SIDE VIEW", 13, INK, bold=True))
    out.append(_rect(sx, sy, ssw, sh, FR4, INK, 1.4))
    out.append(_rect(sx, sy + sh, ssw, 4, METAL, INK, 1.0))
    out.append(_rect(sx, sy - 4, ssw, 4, COPPER, COPPER_DARK, 1.0))
    out.append(_text(sx + ssw + 14, sy + sh / 2 + 4, f"substrate er={er:g}, h={h:g} mm", 11, SOFT))
    out.append(_text(sx + ssw + 14, sy - 6, "patch (copper)", 10, SOFT))
    out.append(_text(sx + ssw + 14, sy + sh + 12, "ground plane", 10, SOFT))
    if freq:
        out.append(_text(sx, sy + sh + 36, f"designed around f = {freq:g} GHz", 11, DIM, italic=True))
    return "".join(out)


# --------------------------------------------------------------- dipole ----

def _draw_dipole(p: dict) -> str:
    length = float(p.get("length_mm", 57.5))
    radius = float(p.get("wire_radius_mm", 0.5))
    freq = float(p.get("freq_ghz", 0) or 0)
    gap = 2.0

    scale = 340.0 / (length * 1.35)
    cx, cy = 300, 250
    total = length * scale
    arm = (total - gap * scale) / 2

    out = [_text(cx, cy - total / 2 - 30, "DIPOLE  -  FRONT VIEW", 13, INK, "middle", bold=True)]
    r = max(radius * scale, 2.4)
    gy1 = cy - total / 2 + arm
    gy2 = gy1 + gap * scale
    out.append(_rect(cx - r, cy - total / 2, 2 * r, arm, COPPER, COPPER_DARK, 1.6, rx=r))
    out.append(_rect(cx - r, gy2, 2 * r, arm, COPPER, COPPER_DARK, 1.6, rx=r))
    out.append(_line(cx, gy1, cx, gy2, FEED, 2.2))
    out.append(_port_dot(cx + 10, (gy1 + gy2) / 2))
    out.append(_port_label(cx + 18, (gy1 + gy2) / 2 - 6))
    out.append(_text(cx + 18, (gy1 + gy2) / 2 + 14, f"gap = {gap:g} mm", 11, FEED))
    out.append(_dim_v(cy - total / 2, cy + total / 2, cx - 40, f"length = {length:g} mm"))
    out.append(_text(cx + 34, cy - total / 2 + 18, f"wire r = {radius:g} mm", 11, SOFT))
    lam_mm = 300.0 / freq if freq else 0
    if lam_mm:
        ls = lam_mm * scale
        ly = cy + total / 2 + 40
        if ls < 560:
            out.append(_dim_h(cx - ls / 2, cx + ls / 2, ly, f"lambda @ {freq:g} GHz = {lam_mm:.1f} mm"))
        else:
            out.append(_text(cx, ly, f"lambda @ {freq:g} GHz = {lam_mm:.1f} mm (outside view)", 11, DIM, "middle"))
    out.append(_text(cx, 540, "center-fed symmetric dipole; MUR outer boundaries", 11, SOFT, "middle", italic=True))
    return "".join(out)


# -------------------------------------------------------------- vivaldi ----

def _draw_vivaldi(p: dict) -> str:
    stub_R = float(p.get("stub_R", 6.0))
    cross_offset = float(p.get("cross_offset", 6.0))
    cavity_y = float(p.get("cavity_y", -40.0))
    f1 = float(p.get("freq_start_ghz", 1.5)); f2 = float(p.get("freq_stop_ghz", 6.5))

    board_w, board_l = 90.0, 150.0  # FR-4 golden board (mm)
    scale = 380.0 / (board_l * 1.15)
    cx = 290
    bw, bl = board_w * scale, board_l * scale
    y0 = (H - 150) / 2 - bl / 2 + 10
    y1 = y0 + bl
    x0 = cx - bw / 2

    out = [_text(cx, y0 - 24, "VIVALDI  -  TOP VIEW", 13, INK, "middle", bold=True)]
    out.append(_rect(x0, y0, bw, bl, RT5880, INK, 1.6))
    # exponential taper slot, opening toward +y (aperture at the bottom edge)
    throat_y = y0 + bl * 0.26
    aperture_half = bw * 0.36
    k = math.log(max(aperture_half / (bw * 0.03), 1.5)) / (bl * 0.74)
    pts_r, pts_l = [], []
    for i in range(41):
        frac = i / 40
        yy = throat_y + frac * (bl * 0.74)
        half = (bw * 0.03) * math.exp(k * frac * (bl * 0.74))
        pts_r.append((cx + half, yy))
        pts_l.append((cx - half, yy))
    slot = "M " + " L ".join(f"{x:.1f} {y:.1f}" for x, y in pts_r)
    slot += f" L {pts_l[-1][0]:.1f} {pts_l[-1][1]:.1f} "
    slot += " L ".join(f"{x:.1f} {y:.1f}" for x, y in reversed(pts_l)) + " Z"
    out.append(f'<path d="{slot}" fill="{PAPER}" stroke="{COPPER_DARK}" stroke-width="1.2"/>')
    # cavity circle above the throat
    cav_r = 6.0 * scale
    cav_y = throat_y - cav_r * 1.5
    out.append(f'<circle cx="{cx:.1f}" cy="{cav_y:.1f}" r="{cav_r:.1f}" fill="{PAPER}" stroke="{COPPER_DARK}" stroke-width="1.2"/>')
    # feed stub from the slot throat down to the board edge
    stub_end_y = y1 - 4
    out.append(_rect(cx - 2.4, pts_r[-1][1], 4.8, stub_end_y - pts_r[-1][1], COPPER, COPPER_DARK, 1.2))
    # port below the board, aperture dimension lower still, caption lowest
    out.append(_line(cx, stub_end_y, cx, y1 + 16, FEED, 1.2, dash="2,3"))
    out.append(_port_dot(cx, y1 + 22))
    out.append(_port_label(cx + 10, y1 + 26))
    out.append(_dim_h(pts_l[-1][0], pts_r[-1][0], y1 + 48, "aperture"))
    out.append(_text(cx, y1 + 78, f"band {f1:g} - {f2:g} GHz  -  board 90 x 150 mm FR-4 class", 11, DIM, "middle", italic=True))
    out.append(_text(cx, y1 + 96, "exponential tapered slot; finite ground; end-fire radiation", 11, SOFT, "middle", italic=True))
    # notes on the right, aligned to the board
    nx = x0 + bw + 24
    out.append(_text(nx, y0 + 24, f"stub_R = {stub_R:g} mm", 11, SOFT))
    out.append(_text(nx, y0 + 42, f"cross_offset = {cross_offset:g} mm", 11, SOFT))
    out.append(_text(nx, y0 + 60, f"cavity_y = {cavity_y:g} mm", 11, SOFT))
    return "".join(out)


# ----------------------------------------------------------------- horn ----

def _draw_horn(p: dict) -> str:
    aw = float(p.get("aperture_W", 60.0))
    ah = float(p.get("aperture_H", 45.0))
    flare = float(p.get("flare_length", 50.0))
    freq = float(p.get("freq_ghz", 24.0) or 0)

    a_wg, b_wg = 10.668, 4.318  # WR-42
    scale = 300.0 / (max(aw, flare * 1.35))
    fl = flare * scale
    ap_h = ah * scale
    ap_w = aw * scale

    # side view (H-plane): height flare
    cx, cy = 260, 170
    wg_b = max(b_wg * scale, 5)
    out = [_text(cx, cy - ap_h / 2 - 22, "HORN  -  SIDE VIEW (H-plane)", 13, INK, "middle", bold=True)]
    out.append(_rect(cx - 42, cy - wg_b / 2, 42, wg_b, METAL, INK, 1.5))
    out.append(_text(cx - 42, cy - wg_b / 2 - 6, "WR-42", 10, SOFT))
    out.append(f'<path d="M {cx:.1f} {cy - wg_b / 2:.1f} L {cx + fl:.1f} {cy - ap_h / 2:.1f} '
               f'L {cx + fl:.1f} {cy + ap_h / 2:.1f} L {cx:.1f} {cy + wg_b / 2:.1f} Z" '
               f'fill="{PAPER}" stroke="{INK}" stroke-width="1.5"/>')
    out.append(_line(cx + fl, cy - ap_h / 2, cx + fl, cy + ap_h / 2, COPPER_DARK, 3.0))
    out.append(_dim_v(cy - ap_h / 2, cy + ap_h / 2, cx + fl + 20, f"H = {ah:g} mm"))
    flare_dim_y = cy + ap_h / 2 + 18
    out.append(_dim_h(cx, cx + fl, flare_dim_y, f"flare = {flare:g} mm"))

    # top view (E-plane): width flare, strictly below the side view + its dim
    ty = flare_dim_y + 46 + ap_w / 2
    wg_a = max(a_wg * scale, 5)
    out.append(_text(cx, ty - ap_w / 2 - 18, "TOP VIEW (E-plane)", 13, INK, "middle", bold=True))
    out.append(_rect(cx - 42, ty - wg_a / 2, 42, wg_a, METAL, INK, 1.5))
    out.append(f'<path d="M {cx:.1f} {ty - wg_a / 2:.1f} L {cx + fl:.1f} {ty - ap_w / 2:.1f} '
               f'L {cx + fl:.1f} {ty + ap_w / 2:.1f} L {cx:.1f} {ty + wg_a / 2:.1f} Z" '
               f'fill="{PAPER}" stroke="{INK}" stroke-width="1.5"/>')
    out.append(_line(cx + fl, ty - ap_w / 2, cx + fl, ty + ap_w / 2, COPPER_DARK, 3.0))
    out.append(_dim_v(ty - ap_w / 2, ty + ap_w / 2, cx + fl + 20, f"W = {aw:g} mm"))
    out.append(_port_dot(cx - 56, cy))
    out.append(_port_label(cx - 62, cy + 16, anchor="end"))
    if freq:
        out.append(_text(cx, ty + ap_w / 2 + 28, f"designed around f = {freq:g} GHz", 11, DIM, italic=True))
    return "".join(out)


_DRAWERS = {"patch": _draw_patch, "dipole": _draw_dipole, "vivaldi": _draw_vivaldi, "horn": _draw_horn}


def svg_for(design) -> str:
    """Full SVG document for a design (duck-typed: .type, .params, .target, .name, .runs, .meta)."""
    antenna_type = (design.type or "patch").lower()
    drawer = _DRAWERS.get(antenna_type, _draw_patch)
    version = int(getattr(design, "meta", {}).get("render_version", 1))
    body = drawer(dict(design.params or {}))
    return _svg_open() + body + _title_block(design, version) + "</svg>"


def render_design(design, out_dir: Path | None = None) -> Path:
    """Write the current view to <design>/preview/design.svg and return the path."""
    out_dir = Path(out_dir) if out_dir else design.preview_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "design.svg"
    path.write_text(svg_for(design), encoding="utf-8")
    return path
