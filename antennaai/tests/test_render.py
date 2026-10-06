"""The SVG build view: every antenna family draws its real dimensions."""

from __future__ import annotations

from antennaai.core.design import DesignManager
from antennaai.sim import render


def _design(tmp_path, atype, params):
    mgr = DesignManager(tmp_path / "designs")
    d = mgr.create_blank("View", antenna_type=atype)
    d.params.update(params)
    d.bump_render_version()
    return d


def test_patch_view_shows_dimensions(tmp_path):
    svg = render.svg_for(_design(tmp_path, "patch", {
        "freq_ghz": 10.5, "patch_W": 11.3, "patch_L": 9.3, "sub_er": 2.2, "sub_h": 1.575}))
    assert "<svg" in svg and "patch_W = 11.3 mm" in svg and "sub_er = 2.2" in svg
    assert "STACKUP" in svg and "rev 1" in svg


def test_dipole_view_shows_length_and_lambda(tmp_path):
    svg = render.svg_for(_design(tmp_path, "dipole", {"freq_ghz": 2.35, "length_mm": 52.6}))
    assert "length = 52.6 mm" in svg and "lambda @ 2.35 GHz" in svg


def test_vivaldi_view_shows_band(tmp_path):
    svg = render.svg_for(_design(tmp_path, "vivaldi", {
        "stub_R": 6.0, "cross_offset": 6.0, "cavity_y": -40.0,
        "freq_start_ghz": 1.5, "freq_stop_ghz": 6.5}))
    assert "band 1.5 - 6.5 GHz" in svg and "cavity_y = -40 mm" in svg


def test_horn_view_shows_aperture(tmp_path):
    svg = render.svg_for(_design(tmp_path, "horn", {
        "freq_ghz": 24.0, "aperture_W": 60.0, "aperture_H": 45.0, "flare_length": 50.0}))
    assert "H = 45 mm" in svg and "W = 60 mm" in svg and "WR-42" in svg


def test_render_design_writes_file(tmp_path):
    d = _design(tmp_path, "patch", {"freq_ghz": 10.5})
    path = render.render_design(d)
    assert path.is_file() and path.stat().st_size > 500
    # render_design is a pure function of state; bumping is the session's job
    version = d.meta["render_version"]
    render.render_design(d)
    assert d.meta["render_version"] == version
    d.bump_render_version()
    svg2 = render.svg_for(d)
    assert f"rev {version + 1}" in svg2
