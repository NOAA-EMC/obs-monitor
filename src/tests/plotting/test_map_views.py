"""Tests for regional map views (obs_monitor.plotting.map_views) and one map per domain."""

from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from obs_monitor.config import ConfigError
from obs_monitor.config.figures import parse_figure_specs
from obs_monitor.plotting import figures as figmod
from obs_monitor.plotting.map_views import map_view, view_for
from obs_monitor.plotting.naming import build_map_filename
from obs_monitor.stats import load_regions

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipelines"))

BOXES = {d.name: d for d in load_regions()[0]}


def test_global_is_unchanged():
    v = view_for(BOXES["Global"])
    assert (v.projection, v.domain, v.figsize, v.round_edge, v.colorbar) == ("plcarr", "global", (12, 6), False, ())
    assert v.is_global


@pytest.mark.parametrize("name, proj, extent", [
    ("NH", "npstere", (-180, 180, 0, 90)),
    ("SH", "spstere", (-180, 180, -90, 0)),
])
def test_hemispheres_are_polar_stereographic_to_the_domain_edge(name, proj, extent):
    v = view_for(BOXES[name])
    assert v.projection == proj and v.domain[0] == "custom" and v.domain[1]["extent"] == extent
    assert v.round_edge and not v.axis_labels


def test_conus_is_lambert_around_the_box():
    box = BOXES["CONUS"]
    v = view_for(box)
    west, east, south, north = v.domain[1]["extent"]
    assert v.projection == "lambert"
    assert west < box.lon_min and east > box.lon_max and south < box.lat_min and north > box.lat_max
    assert v.domain[1]["cenlat"] == pytest.approx((box.lat_min + box.lat_max) / 2)
    assert v.domain[1]["cenlon"] == pytest.approx((box.lon_min + box.lon_max) / 2)


def test_box_near_the_equator_is_zoomed_plate_carree():
    v = view_for(BOXES["Africa"])
    assert v.projection == "plcarr" and v.domain[0] == "custom" and v.axis_labels
    assert v.domain[1]["xticks"] and v.domain[1]["yticks"]


def test_box_across_the_dateline():
    v = map_view("Pacific", 30, 60, 150, -130)             # 150E to 130W
    assert v.projection == "lambert" and v.domain[1]["cenlon"] == pytest.approx(-170)
    west, east, _, _ = v.domain[1]["extent"]
    assert east - west > 80


def test_file_names():
    assert build_map_filename("o", "v", "assimilated_mean", label="ombg") == "o_v_assimilated_mean_ombg_map.png"
    assert build_map_filename("o", "v", "assimilated_mean", label="ombg", domain="Global") == \
        "o_v_assimilated_mean_ombg_map.png"
    assert build_map_filename("o", "v", "assimilated_mean", label="ombg", domain="NH") == \
        "o_v_assimilated_mean_ombg_NH_map.png"
    assert build_map_filename("o", "v", "coverage", domain="CONUS") == "o_v_coverage_CONUS_map.png"


def test_domains_allowed_on_map_types():
    specs = parse_figure_specs([{"type": "map_gridded", "field": "ombg", "stat": "mean", "qc": "assimilated",
                                 "domains": ["Global", "NH"]},
                                {"type": "coverage_map", "domains": ["CONUS"]},
                                {"type": "scatter_map", "field": "ombg", "qc": "assimilated", "domains": ["SH"]}],
                               "test")
    assert [s.domains for s in specs] == [("Global", "NH"), ("CONUS",), ("SH",)]
    with pytest.raises(ConfigError, match="domains"):
        parse_figure_specs([{"type": "coverage_map", "domains": "NH"}], "test")


def test_round_edge_only_when_asked():
    ax = MagicMock(spec=["set_boundary", "transAxes"])
    fig = MagicMock(axes=[ax])
    figmod._finish_map(fig, {})
    ax.set_boundary.assert_not_called()
    figmod._finish_map(fig, {"round_edge": True})
    ax.set_boundary.assert_called_once()


# ---------------------------------------------------------------------------
# End to end: one map per domain, recorded for the report
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def run(tmp_path_factory):
    from test_report import CYCLES, write_diags
    from obs_monitor.config import RunConfig
    from obs_monitor.pipelines.run import run_window
    tmp = tmp_path_factory.mktemp("maps")
    write_diags(tmp / "diags")
    rc = RunConfig.from_dict({
        "cycles": {"start": f"{CYCLES[0]:%Y%m%d%H}", "end": f"{CYCLES[-1]:%Y%m%d%H}"},
        "source": {"type": "glob", "template": str(tmp / "diags") + "/diag_{obs_space}_{cycle:%Y%m%d%H}.nc"},
        "obs_spaces": ["prepbufr_adpsfc"], "output_dir": str(tmp / "out"), "work_dir": str(tmp / "w")})
    specs = parse_figure_specs([{"type": "map_gridded", "field": "ombg", "stat": "mean", "qc": "assimilated",
                                 "domains": ["Global", "NH", "SH", "CONUS", "Nowhere"]},
                                {"type": "coverage_map"}], "test")
    with patch("emcpy.plots.create_plots.CreatePlot.add_map_features", lambda self, *a, **k: None):
        result = run_window(rc, default_figures=specs, write_status=False)
    return tmp / "out", result.obs_spaces[0]


def test_one_map_per_domain(run):
    out, st = run
    names = sorted(p.name for p in out.glob("*_map.png"))
    stem = "prepbufr_adpsfc_stationPressure_assimilated_mean_ombg"
    assert names == sorted([f"{stem}_map.png", f"{stem}_NH_map.png", f"{stem}_SH_map.png", f"{stem}_CONUS_map.png",
                            "prepbufr_adpsfc_stationPressure_coverage_map.png"])
    assert any("Nowhere" in why and "regions.yaml" in why for why in st.figures_skipped)


def test_report_details_carry_the_map_domain(run):
    _, st = run
    by_name = {Path(d["path"]).name: d for d in st.figure_details}
    stem = "prepbufr_adpsfc_stationPressure_assimilated_mean_ombg"
    assert by_name[f"{stem}_map.png"]["domain"] == "Global"
    assert by_name[f"{stem}_NH_map.png"]["domain"] == "NH"
    assert by_name["prepbufr_adpsfc_stationPressure_coverage_map.png"]["domain"] is None    # Global only: always shown
