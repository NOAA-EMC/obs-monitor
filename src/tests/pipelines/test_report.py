"""Tests for the experiment report (obs_monitor.pipelines.report) and the figure details it is built from."""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import matplotlib.pyplot as plt
import pytest

from obs_monitor.config import RunConfig
from obs_monitor.pipelines import experiment, report
from obs_monitor.pipelines.run import STATUS_FILE, run_window
from obs_monitor.plotting import figures as figmod
from obs_monitor.plotting.summary_figures import PlotResult

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ioda"))
from ioda_fixtures import write_adpsfc  # noqa: E402

CYCLES = [datetime(2026, 10, 11) + timedelta(hours=6 * i) for i in range(4)]
START, END = f"{CYCLES[0]:%Y%m%d%H}", f"{CYCLES[-1]:%Y%m%d%H}"


@pytest.fixture(autouse=True)
def no_coastlines():
    """Coastlines need a cartopy download; not available in CI."""
    with patch("emcpy.plots.create_plots.CreatePlot.add_map_features", lambda self, *a, **k: None):
        yield


def write_diags(folder: Path, skip=()):
    for c in CYCLES:
        if c not in skip:
            write_adpsfc(folder / f"diag_prepbufr_adpsfc_{c:%Y%m%d%H}.nc", cycle=c, n=300)


def page_data(path: Path) -> dict:
    """The JSON the report page is built from."""
    text = path.read_text()
    blob = re.search(r'<script type="application/json" id="data">(.*?)</script>', text, re.S).group(1)
    return json.loads(blob.replace("<\\/", "</"))


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    """One experiment run (4 cycles, one missing) shared by the tests that only read its output."""
    tmp = tmp_path_factory.mktemp("expt") / "my_expt"
    write_diags(tmp / "diags", skip=[CYCLES[1]])
    with patch("emcpy.plots.create_plots.CreatePlot.add_map_features", lambda self, *a, **k: None):
        code = experiment.main(["--input", str(tmp / "diags"), "--start", START, "--end", END,
                                "--output", str(tmp / "out")])
    assert code == 0
    return tmp / "out"


# ---------------------------------------------------------------------------
# Figure details recorded by the run
# ---------------------------------------------------------------------------

def test_plot_result_add_finds_domain_from_file_name():
    r = PlotResult()
    r.add([Path("a_stationPressure_assimilated_mean_ombg_NH_timeseries.png"), Path("a_ombg_map.png")],
          "time_series", "stationPressure", field="ombg", stat="mean", qc="assimilated", domains=["Global", "NH"])
    assert [d["domain"] for d in r.details] == ["NH", None]
    assert len(r.written) == len(r.details) == 2
    assert r.details[0] == {"type": "time_series", "variable": "stationPressure", "field": "ombg", "stat": "mean",
                            "qc": "assimilated", "channel": None, "domain": "NH"}


def test_status_lists_details_for_every_figure(run):
    st = json.loads((run / STATUS_FILE).read_text())["obs_spaces"][0]
    details = st["figure_details"]
    assert [d["path"] for d in details] == st["figures"] and len(details) == st["figures_written"] > 0
    assert {d["type"] for d in details} >= {"count_series", "time_series", "map_gridded", "coverage_map"}
    assert all(d["variable"] == "stationPressure" for d in details)
    for d in details:
        if d["path"].endswith("_timeseries.png"):
            assert d["path"].endswith(f"_{d['domain']}_timeseries.png"), d
        elif d["type"] == "map_gridded":                      # one per domain: Global keeps the old name
            suffix = "_map.png" if d["domain"] == "Global" else f"_{d['domain']}_map.png"
            assert d["domain"] and d["path"].endswith(suffix), d
        else:
            assert d["domain"] is None, d                       # Global-only maps: shown for every domain


def test_stamp_is_drawn_only_when_given(tmp_path):
    class One(figmod.FigureBase):
        def _render(self):
            fig = plt.figure()
            return [(fig, self.output_dir / "x.png")]
    kept = []
    with patch.object(figmod.plt, "close", side_effect=kept.append):
        One(None, {}, "t", "v", "s", tmp_path).save()
        One(None, {"stamp": "my_expt, 2026101100-2026101118"}, "t", "v", "s", tmp_path).save()
    assert [[t.get_text() for t in f.texts] for f in kept] == [[], ["my_expt, 2026101100-2026101118"]]


def test_workflow_figures_have_no_stamp(tmp_path):
    """run_window without a stamp (the workflow) must not change the website's images."""
    write_diags(tmp_path / "diags")
    rc = RunConfig.from_dict({
        "cycles": {"start": START, "end": END},
        "source": {"type": "glob", "template": str(tmp_path / "diags") + "/diag_{obs_space}_{cycle:%Y%m%d%H}.nc"},
        "obs_spaces": ["prepbufr_adpsfc"], "output_dir": str(tmp_path / "out"), "work_dir": str(tmp_path / "w")})
    texts = []
    real = figmod.plt.close

    def close(fig):
        texts.extend(t.get_text() for t in fig.texts)
        real(fig)
    with patch.object(figmod.plt, "close", side_effect=close):
        run_window(rc)
    assert texts == []


# ---------------------------------------------------------------------------
# The report
# ---------------------------------------------------------------------------

def test_experiment_writes_report_with_every_figure(run, capsys):
    path = run / report.REPORT_FILE
    data = page_data(path)
    st = json.loads((run / STATUS_FILE).read_text())["obs_spaces"][0]
    assert sorted(f["file"] for f in data["figs"]) == sorted(Path(p).name for p in st["figures"])
    assert all(f["src"].startswith("data:image/png;base64,") for f in data["figs"])
    assert data["name"] == "my_expt"                         # folder above "diags"
    assert data["window"] == f"{START}–{END}" and data["n_cycles"] == 4
    row = data["status"][0]
    assert row["status"] == "partial" and row["missing"] == [f"{CYCLES[1]:%Y%m%d%H}"]
    assert "<title>my_expt · obs-monitor report</title>" in path.read_text()


def test_figures_in_check_order(run):
    order = [g for g, _ in report.GROUPS]
    groups = [f["group"] for f in page_data(run / report.REPORT_FILE)["figs"]]
    assert groups == sorted(groups, key=order.index)
    assert groups[0] == "counts"


def test_global_domain_first(run):
    doms = [f["dom"] for f in page_data(run / report.REPORT_FILE)["figs"] if f["group"] == "stats"]
    assert doms[0] == "Global"


def test_report_is_self_contained(run):
    text = (run / report.REPORT_FILE).read_text()
    assert not re.search(r'(src|href)="(https?:)?//', text)          # nothing loaded from the internet
    assert "<script src" not in text and "<link" not in text


def test_linked_report_points_at_the_pngs(run, tmp_path):
    path = report.write_report(run, linked=True)
    data = page_data(path)
    assert "data:image" not in path.read_text()
    for f in data["figs"]:
        assert not Path(f["src"]).is_absolute() and ".." not in Path(f["src"]).parts
        assert (run / f["src"]).is_file()
    report.write_report(run)                                       # back to embedded for the other tests


def test_missing_png_is_left_out(run, tmp_path, caplog):
    status = json.loads((run / STATUS_FILE).read_text())
    status["obs_spaces"][0]["figure_details"].append(
        {"path": "gone.png", "type": "map_gridded", "variable": "stationPressure"})
    status["obs_spaces"][0]["figure_details"].append(
        {"path": "../outside.png", "type": "map_gridded", "variable": "stationPressure"})
    (tmp_path.parent / "outside.png").write_bytes(b"x")
    with caplog.at_level(logging.WARNING, logger="obs_monitor.report"):
        figs, _, missing = report.collect(status, run)
    names = [f["file"] for f in figs]
    assert missing == 2 and "gone.png" not in names and "outside.png" not in names


def test_text_is_escaped(run, tmp_path):
    """Error messages and names come from data: they must never become markup."""
    status = json.loads((run / STATUS_FILE).read_text())
    status["obs_spaces"][0]["figures_failed"] = ["</script><script>alert(1)</script>"]
    html = report.build_html(status, [], "<b>x</b>")
    assert "</script><script>alert(1)" not in html
    assert "<title>&lt;b&gt;x&lt;/b&gt; · obs-monitor report</title>" in html
    blob = re.search(r'id="data">(.*?)</script>', html, re.S).group(1)
    assert json.loads(blob.replace("<\\/", "</"))["status"][0]["failed"] == ["</script><script>alert(1)</script>"]


def test_no_figures_still_writes_a_page(tmp_path):
    status = {"cycles": [START, END], "summary": "", "written_at": "",
              "obs_spaces": [{"obs_space": "prepbufr_adpsfc", "status": "no_data", "cycles_with_data": 0,
                              "cycles_expected": 2, "missing_cycles": [START, END], "figures_written": 0}]}
    (tmp_path / STATUS_FILE).write_text(json.dumps(status))
    data = page_data(report.write_report(tmp_path, name="empty"))
    assert data["figs"] == [] and data["status"][0]["status"] == "no_data"


def test_stale_and_unreadable_reasons_shown():
    status = {"cycles": ["2026101100", "2026101106", "2026101112"], "obs_spaces": [{
        "obs_space": "o", "status": "partial", "missing_cycles": ["2026101100", "2026101106"],
        "stale_cycles": {"2026101100": "summary version 1, current 2"},
        "unreadable_cycles": {"2026101106": "OSError: bad"}}]}
    assert report._status_rows(status)[0]["missing"] == ["2026101100 (summary version 1, current 2)",
                                                         "2026101106 (unreadable)"]


def test_large_report_warns(run, caplog, monkeypatch):
    monkeypatch.setattr(report, "LARGE_REPORT_BYTES", 1)
    with caplog.at_level(logging.WARNING, logger="obs_monitor.report"):
        report.write_report(run)
    assert "--linked" in caplog.text


@pytest.mark.parametrize("d, text", [
    ({"type": "count_series", "domain": "Global"}, "Observation counts by QC class · Global"),
    ({"type": "time_series", "field": "ombg", "stat": "rms", "qc": "assimilated", "domain": "NH"},
     "O-F RMS, assimilated · NH"),
    ({"type": "map_gridded", "field": "oman", "stat": "mean", "qc": "assimilated"},
     "O-A mean map, assimilated, whole window"),
    ({"type": "coverage_map", "qc": "assimilated"}, "Coverage, assimilated, newest cycle"),
    ({"type": "channel_series", "channel": 7}, "Channel 7: counts, O-F / O-A and std over time"),
    ({"type": "something_new"}, "something_new"),
])
def test_captions(d, text):
    assert report.caption(d) == text


# ---------------------------------------------------------------------------
# Options and the rebuild command
# ---------------------------------------------------------------------------

def basic(tmp_path, *extra):
    return experiment.main(["--input", str(tmp_path / "diags"), "--start", START, "--end", END,
                            "--output", str(tmp_path / "out"), *extra])


def test_no_report_and_name(tmp_path, capsys):
    write_diags(tmp_path / "diags")
    assert basic(tmp_path, "--no-report") == 0
    assert not (tmp_path / "out" / report.REPORT_FILE).exists()
    assert "Report:" not in capsys.readouterr().out
    assert basic(tmp_path, "--name", "control run") == 0
    assert page_data(tmp_path / "out" / report.REPORT_FILE)["name"] == "control run"
    assert f"Report: {tmp_path / 'out' / report.REPORT_FILE}" in capsys.readouterr().out


def test_run_yaml_report_settings(tmp_path):
    write_diags(tmp_path / "diags")
    cfg = tmp_path / "run.yaml"
    base = (f"cycles: {{start: {START}, end: {END}}}\n"
            f"source: {{type: glob, template: '{tmp_path}/diags/diag_{{obs_space}}_{{cycle:%Y%m%d%H}}.nc'}}\n"
            f"obs_spaces: [prepbufr_adpsfc]\noutput_dir: {tmp_path}/out\nwork_dir: {tmp_path}/work\n")
    cfg.write_text(base + "report: {name: yaml_name, linked: true}\n")
    assert experiment.main(["--config", str(cfg)]) == 0
    text = (tmp_path / "out" / report.REPORT_FILE).read_text()
    assert page_data(tmp_path / "out" / report.REPORT_FILE)["name"] == "yaml_name" and "data:image" not in text
    assert experiment.main(["--config", str(cfg), "--name", "cli_name"]) == 0      # command line wins
    assert page_data(tmp_path / "out" / report.REPORT_FILE)["name"] == "cli_name"
    cfg.write_text(base + "report: {title: nope}\n")
    assert experiment.main(["--config", str(cfg)]) == 2


@pytest.mark.parametrize("desc, output, name", [
    ({"type": "glob", "template": "/s/myexpt/diags/diag_{obs_space}_{cycle:%Y%m%d%H}.nc"}, "/s/o", "myexpt"),
    ({"type": "glob", "template": "/s/run42/diag_{obs_space}_{cycle:%Y%m%d%H}.nc"}, "/s/o", "run42"),
    ({"type": "com", "comroot": "/scratch/COMROOT/prjedi"}, "/s/o", "prjedi"),
    ({"type": "glob", "template": "/data/diag_{obs_space}_{cycle:%Y%m%d%H}.nc"}, "/s/obsmon_x", "obsmon_x"),
    (None, "/s/out_dir", "out_dir"),
])
def test_default_name(desc, output, name):
    assert experiment.default_name(desc, Path(output)) == name


def test_rebuild_command(run, capsys):
    assert report.main([str(run), "--name", "rebuilt"]) == 0
    assert page_data(run / report.REPORT_FILE)["name"] == "rebuilt"
    assert "Report:" in capsys.readouterr().out
    report.write_report(run, name="my_expt")


def test_rebuild_command_needs_a_status_file(tmp_path):
    assert report.main([str(tmp_path)]) == 2


# ---------------------------------------------------------------------------
# Smaller embedded figures
# ---------------------------------------------------------------------------

def _embedded(path: Path) -> list[bytes]:
    import base64
    return [base64.b64decode(f["src"].split(",", 1)[1]) for f in page_data(path)["figs"]]


def test_embedded_figures_use_a_palette_and_keep_their_size(run):
    from PIL import Image
    import io
    report.write_report(run)
    st = json.loads((run / STATUS_FILE).read_text())["obs_spaces"][0]
    data = _embedded(run / report.REPORT_FILE)
    names = [f["file"] for f in page_data(run / report.REPORT_FILE)["figs"]]
    on_disk = {Path(p).name: run / p for p in st["figures"]}
    assert all(Image.open(io.BytesIO(b)).mode == "P" for b in data)          # 256-colour palette
    assert sum(map(len, data)) < 0.7 * sum(p.stat().st_size for p in on_disk.values())
    for name, b in zip(names, data):
        with Image.open(on_disk[name]) as a:
            assert Image.open(io.BytesIO(b)).size == a.size, name              # same pixel count


def test_palette_looks_the_same(run):
    """Mean difference under 1 of 255 on every figure: invisible, colour scales stay smooth."""
    import io
    import numpy as np
    from PIL import Image
    st = json.loads((run / STATUS_FILE).read_text())["obs_spaces"][0]
    for rel in st["figures"]:
        raw = (run / rel).read_bytes()
        a = np.asarray(Image.open(io.BytesIO(raw)).convert("RGB"), np.int16)
        b = np.asarray(Image.open(io.BytesIO(report.compact_png(raw))).convert("RGB"), np.int16)
        assert np.abs(a - b).mean() < 1.0, rel


def test_original_pngs_option_embeds_exact_bytes(run):
    assert report.main([str(run), "--original-pngs"]) == 0
    st = json.loads((run / STATUS_FILE).read_text())["obs_spaces"][0]
    order = [f["file"] for f in page_data(run / report.REPORT_FILE)["figs"]]
    by_name = {Path(p).name: (run / p).read_bytes() for p in st["figures"]}
    assert _embedded(run / report.REPORT_FILE) == [by_name[n] for n in order]
    report.write_report(run, name="my_expt")


def test_compact_png_leaves_odd_inputs_alone(tmp_path):
    import io
    from PIL import Image
    assert report.compact_png(b"not a png") == b"not a png"
    see_through = Image.new("RGBA", (40, 40), (255, 0, 0, 0))
    buf = io.BytesIO()
    see_through.save(buf, "PNG")
    assert report.compact_png(buf.getvalue()) == buf.getvalue()             # transparency kept as is
