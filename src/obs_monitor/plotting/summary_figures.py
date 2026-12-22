"""
obs_monitor.plotting.summary_figures
====================================

Figures from summaries (``obs_monitor.stats``).

::

    stacked = stack_cycles(summaries, cycles)            # obs_monitor.stats
    result = plot_obs_space(stacked, "prepbufr_adpsfc", specs, output_dir)
    result.written, result.failed

The rendering is the same as for the old stat files: :func:`time_series_dataset` and
:func:`gridded_dataset` reshape a stacked summary into exactly what
:class:`~obs_monitor.plotting.figures.TimeSeriesFigure` and
:class:`~obs_monitor.plotting.figures.MapGriddedFigure` already take, and the
file names come from :mod:`~obs_monitor.plotting.naming`, so the website's
PNG names don't change.

Differences from the stat-file figures
--------------------------------------
* Missing cycles are NaN in the summary, so time series show a gap (no stub files).
* The map is the count-weighted mean over the window (every assimilated ob
  counts once), instead of the unweighted mean of per-cycle cell means.
* Map colour limits default to symmetric about zero for means.
* A figure that fails is logged and recorded in ``result.failed``; the others
  are still made.
* A single-channel obs space (e.g. VIIRS AOD) is plotted like conventional data;
  multi-channel figures are skipped until Phase C.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Sequence

import numpy as np
import pandas as pd
import xarray as xr

from obs_monitor.config.figures import CHANNEL_TYPES, FigureSpec
from obs_monitor.stats.regions import load_regions
from obs_monitor.stats.summary import FIELD_QC, QC_CLASSES, _class_masks

from obs_monitor.plotting.figures import build_figure
from obs_monitor.plotting.map_views import view_for
from obs_monitor.plotting.naming import _safe_stem, build_site_radiance_filename, channel_label, stat_name

logger = logging.getLogger(__name__)

FIELD_LABELS = {"ombg": "O-F", "oman": "O-A", "obs": "Obs"}
STAT_LABELS = {"mean": "Mean", "rms": "RMS", "std": "Std Dev", "count": "Count"}


@dataclass
class PlotResult:
    """
    What :func:`plot_obs_space` made. ``details`` has one entry per path in
    ``written``, in the same order: what the figure shows (``type``,
    ``variable``, ``field``, ``stat``, ``qc``, ``channel``, ``domain``), so a
    report can group and filter figures without parsing file names. Keys that
    don't apply are ``None``.
    """
    written: list[Path] = field(default_factory=list)
    failed: list[tuple[str, str]] = field(default_factory=list)     # (figure description, error)
    skipped: list[tuple[str, str]] = field(default_factory=list)    # (figure description, reason)
    details: list[dict] = field(default_factory=list)

    def add(self, paths: Sequence[Path], spec_type: str, variable: str, *, field: str | None = None,
            stat: str | None = None, qc: str | None = None, channel: int | None = None,
            domains: Sequence[str] = (), domain: str | None = None) -> None:
        """
        Record written figures. ``domain`` applies to all of them; otherwise a
        path ending in ``_<domain>_timeseries.png`` gets that domain.
        """
        for path in paths:
            name = Path(path).name
            found = next((d for d in domains if name.endswith(f"_{_safe_stem(d)}_timeseries.png")), None)
            domain_here = domain or found
            self.written.append(Path(path))
            self.details.append({"type": spec_type, "variable": variable, "field": field, "stat": stat,
                                 "qc": qc, "channel": channel, "domain": domain_here})


# ---------------------------------------------------------------------------
# Summary -> figure Datasets
# ---------------------------------------------------------------------------

def _select_channel(da: xr.DataArray, channel: int | None) -> xr.DataArray:
    if "channel" in da.dims:
        if channel is None:
            raise ValueError("summary has a channel dimension; pass channel=")
        return da.sel(channel=channel)
    return da


def time_series_dataset(stacked: xr.Dataset, field: str, stat: str, qc: str,
                        channel: int | None = None) -> xr.Dataset:
    """
    ``<field>_<stat>`` for one QC class, shaped for ``TimeSeriesFigure``:
    variable ``<qc>_<stat>`` with dims ``(analysisCycle, dim_0)`` and a
    ``statisticDomain`` coordinate.
    """
    var = f"{field}_{stat}"
    if var not in stacked:
        raise KeyError(f"summary has no '{var}'")
    da = _select_channel(stacked[var], channel).sel(qc_class=qc).transpose("cycle", "domain")
    return xr.Dataset(
        {stat_name(qc, stat): (("analysisCycle", "dim_0"), da.values.astype(float))},
        coords={"analysisCycle": stacked["cycle"].values,
                "statisticDomain": ("dim_0", stacked["domain"].values.astype(str))},
        attrs=dict(stacked.attrs),
    )


def gridded_dataset(stacked: xr.Dataset, field: str, stat: str, qc: str,
                    channel: int | None = None) -> xr.Dataset:
    """
    Window-total gridded field shaped for ``MapGriddedFigure``: variable
    ``<qc>_<stat>`` on ``(binsYDim, binsXDim)`` with 2-D ``latitude`` /
    ``longitude`` coordinates (bin centres).

    How the window mean is computed
    -------------------------------
    Each cycle's summary stores, per 2.5° box, a mean ``m_c`` and a count
    ``n_c``. Since mean x count = sum, the window mean is::

        mean = sum_c(m_c * n_c) / sum_c(n_c)

    i.e. the mean of every ob in the box over the whole window, each ob
    counted once. This is count-weighted: a cycle with 300 obs in a box
    counts 300 times as much as a cycle with 1. (The old stat-file maps took
    the unweighted mean of per-cycle means, which over-weights sparse cycles.)
    Example: cycles with (mean, count) = (1, 1), (3, 3), (-2, 1) give
    (1 + 9 - 2) / 5 = 1.6, not (1 + 3 - 2) / 3 = 0.67.

    Missing cycles (NaN in the stacked summary) and boxes with no obs in a
    cycle contribute nothing to either sum. Boxes with no obs in the whole
    window are NaN (blank on the map), never 0. ``stat="count"`` returns the
    total count ``sum_c(n_c)`` instead. ``n_cycles`` is the number of cycles
    with any data.
    """
    gqc = stacked.attrs.get("gridded_qc", "assimilated")
    if qc != gqc:
        raise ValueError(f"summaries hold gridded fields for qc '{gqc}' only, not '{qc}'")
    mean_var, count_var = f"{field}_gridded_mean", f"{field}_gridded_count"
    if mean_var not in stacked:
        raise KeyError(f"summary has no '{mean_var}'")
    m = _select_channel(stacked[mean_var], channel).transpose("cycle", "lat", "lon").values.astype(float)
    n = _select_channel(stacked[count_var], channel).transpose("cycle", "lat", "lon").values.astype(float)
    n = np.nan_to_num(n)                               # missing cycles are NaN
    total = np.nansum(np.where(n > 0, m * n, 0.0), axis=0)
    count = n.sum(axis=0)
    with np.errstate(invalid="ignore", divide="ignore"):
        values = total / count if stat == "mean" else count
    values = np.where(count > 0, values, np.nan)

    lon2d, lat2d = np.meshgrid(stacked["lon"].values, stacked["lat"].values)
    n_cycles = int(np.any(n > 0, axis=(1, 2)).sum())
    return xr.Dataset(
        {stat_name(qc, stat): (("binsYDim", "binsXDim"), values)},
        coords={"latitude": (("binsYDim", "binsXDim"), lat2d),
                "longitude": (("binsYDim", "binsXDim"), lon2d),
                "n_cycles": n_cycles},
        attrs=dict(stacked.attrs),
    )


def count_series_dataset(stacked: xr.Dataset, field: str, qcs: Sequence[str],
                         channel: int | None = None) -> xr.Dataset:
    """
    ``<field>_count`` for several QC classes, shaped for ``CountSeriesFigure``:
    one variable per class on ``(analysisCycle, dim_0)`` with a
    ``statisticDomain`` coordinate. Missing cycles stay NaN (gaps).
    """
    var = f"{field}_count"
    if var not in stacked:
        raise KeyError(f"summary has no '{var}'")
    da = _select_channel(stacked[var], channel)
    return xr.Dataset(
        {qc: (("analysisCycle", "dim_0"), da.sel(qc_class=qc).transpose("cycle", "domain").values.astype(float))
         for qc in qcs},
        coords={"analysisCycle": stacked["cycle"].values,
                "statisticDomain": ("dim_0", stacked["domain"].values.astype(str))},
        attrs=dict(stacked.attrs),
    )


def latest_points_dataset(ds: xr.Dataset, field: str, cycle: datetime, channel: int | None = None) -> xr.Dataset:
    """
    The newest cycle's observations, shaped for the latest-cycle maps:
    ``latitude``/``longitude`` on ``Location``, one boolean variable per QC
    class (same rules as the summaries, see :mod:`obs_monitor.stats.summary`),
    and ``<qc>_<field>`` with the field's value where the observation is in
    that class (NaN elsewhere). ``ds`` is :func:`obs_monitor.io.read_ioda`
    output; for a multi-channel file pass ``channel``, a single-channel file is squeezed.
    """
    if "channel" in ds.dims:
        if channel is not None:
            if channel not in ds["channel"].values:
                raise KeyError(f"diag file has no channel {channel}")
            ds = ds.sel(channel=channel, drop=True)
        elif ds.sizes["channel"] == 1:
            ds = ds.isel(channel=0, drop=True)
        else:
            raise ValueError("multi-channel diag file: pass channel=")
    if field not in ds:
        raise KeyError(f"diag file has no '{field}'")
    values = ds[field].values.astype(float)
    qc_name = next((q for q in FIELD_QC[field] if q in ds), None)
    masks = _class_masks(values, ds[qc_name].values if qc_name else None)
    data = {}
    for i, qc in enumerate(QC_CLASSES):
        data[qc] = (("Location",), masks[i])
        data[f"{qc}_{field}"] = (("Location",), np.where(masks[i], values, np.nan))
    return xr.Dataset(data, coords={"latitude": ("Location", ds["latitude"].values),
                                    "longitude": ("Location", ds["longitude"].values)},
                      attrs={**ds.attrs, "cycle": f"{cycle:%Y%m%d%H}"})


def _qc_domain(stacked: xr.Dataset, var: str, qc: str, domain: str) -> xr.DataArray:
    if var not in stacked:
        raise KeyError(f"summary has no '{var}'")
    if domain not in stacked["domain"].values:
        raise KeyError(f"domain '{domain}' not in regions.yaml")
    return stacked[var].sel(qc_class=qc, domain=domain)


def channel_matrix_dataset(stacked: xr.Dataset, field: str, stat: str, qc: str, domain: str) -> xr.Dataset:
    """``<field>_<stat>`` for one QC class and domain as a ``(channel, cycle)`` matrix (``value``)."""
    da = _qc_domain(stacked, f"{field}_{stat}", qc, domain).transpose("channel", "cycle")
    return xr.Dataset({"value": da.astype(float)}, attrs=dict(stacked.attrs))


def channel_window_dataset(stacked: xr.Dataset, qc: str, domain: str) -> xr.Dataset:
    """
    One number per channel over the window, for ``ChannelSummaryFigure``:
    ``count`` (total O-F obs) and ``mean_<field>``, the count-weighted mean
    over cycles (every ob counts once, as in :func:`gridded_dataset`).
    """
    out = {"count": _qc_domain(stacked, "ombg_count", qc, domain).fillna(0).sum("cycle")}
    for f in ("ombg", "oman"):
        if f"{f}_mean" not in stacked:
            continue
        n = _qc_domain(stacked, f"{f}_count", qc, domain).fillna(0)
        m = _qc_domain(stacked, f"{f}_mean", qc, domain)
        total = (m.fillna(0) * n).sum("cycle")
        count = n.sum("cycle")
        out[f"mean_{f}"] = (total / count).where(count > 0)
    return xr.Dataset(out, attrs=dict(stacked.attrs))


def channel_series_dataset(stacked: xr.Dataset, channel: int, qc: str, domain: str) -> xr.Dataset:
    """One channel's time series for ``ChannelSeriesFigure``: counts by QC class, mean O-F/O-A, O-F std."""
    one = stacked.sel(channel=channel)
    data = {f"count_{q}": ("analysisCycle", _qc_domain(one, "ombg_count", q, domain).values.astype(float))
            for q in QC_CLASSES}
    for f in ("ombg", "oman"):
        if f"{f}_mean" in one:
            data[f"mean_{f}"] = ("analysisCycle", _qc_domain(one, f"{f}_mean", qc, domain).values.astype(float))
    data["std_ombg"] = ("analysisCycle", _qc_domain(one, "ombg_std", qc, domain).values.astype(float))
    return xr.Dataset(data, coords={"analysisCycle": stacked["cycle"].values}, attrs=dict(stacked.attrs))


# ---------------------------------------------------------------------------
# Specs -> PNGs
# ---------------------------------------------------------------------------

def _describe(spec: FigureSpec) -> str:
    return " ".join(p for p in (spec.type, spec.field, spec.qc or ",".join(spec.qcs), spec.stat) if p)


def _cycle_span(stacked: xr.Dataset) -> str:
    c = pd.to_datetime(stacked["cycle"].values)
    return f"{c[0]:%Y%m%d%H}-{c[-1]:%Y%m%d%H}"


def _time_series_figure_spec(spec: FigureSpec, stacked: xr.Dataset) -> tuple[dict, list[str]]:
    """Figure spec dict for TimeSeriesFigure, and the requested domains not in regions.yaml."""
    variable, units = stacked.attrs.get("variable", ""), stacked.attrs.get("units", "")
    known = [str(d) for d in stacked["domain"].values]
    domains = list(spec.domains) if spec.domains else known
    unknown = [d for d in domains if d not in known]
    if unknown:
        logger.warning("Domain(s) %s not in regions.yaml (%s); skipped.", unknown, known)
    title = (f"{{ob_type}} {{domain}} Time Series — {spec.qc.title()} {STAT_LABELS[spec.stat]} "
             f"{FIELD_LABELS[spec.field]}")
    y_label = "count" if spec.stat == "count" else f"{variable} ({units})" if units else variable
    return {"label": spec.field,
            "domains": [d for d in domains if d in known],
            "title": spec.options.get("title", title),
            "y_label": spec.options.get("y_label", y_label)}, unknown


def _map_figure_spec(spec: FigureSpec, ds: xr.Dataset, stacked: xr.Dataset) -> dict:
    variable, units = stacked.attrs.get("variable", ""), stacked.attrs.get("units", "")
    data = ds[stat_name(spec.qc, spec.stat)].values
    title = (f"{{ob_type}} {FIELD_LABELS[spec.field]} — {spec.qc.title()} {STAT_LABELS[spec.stat]}, "
             f"{int(ds['n_cycles'])} cycles {_cycle_span(stacked)}")
    out = {"label": spec.field,
           "title": spec.options.get("title", title),
           "colorbar_label": spec.options.get(
               "colorbar_label", "count" if spec.stat == "count" else f"{variable} ({units})" if units else variable),
           "cmap": spec.options.get("cmap", "coolwarm" if spec.stat == "mean" else "viridis"),
           "projection": spec.options.get("projection", "plcarr"),
           "domain": spec.options.get("map_domain", "global"),
           "vmin": spec.options.get("vmin"),
           "vmax": spec.options.get("vmax")}
    if spec.stat == "mean" and out["vmin"] is None and out["vmax"] is None and np.isfinite(data).any():
        lim = float(np.nanmax(np.abs(data)))
        out["vmin"], out["vmax"] = -lim, lim
    return out


def plot_obs_space(
    stacked: xr.Dataset | None,
    ob_type: str,
    specs: Sequence[FigureSpec],
    output_dir: str | Path,
    latest: tuple[datetime, xr.Dataset] | None = None,
    site: str | None = None,
    stamp: str | None = None,
) -> PlotResult:
    """
    Make every figure in ``specs`` for one obs space and variable.

    Parameters
    ----------
    stacked
        Output of :func:`obs_monitor.stats.stack_cycles` (``None`` = no data at all).
    ob_type
        Name used in file names and titles: the obs space's ``label``
        (``web_name`` if set).
    specs
        ``obs_space.figures`` or :func:`obs_monitor.config.load_default_figures`.
    output_dir
        Where the PNGs go.
    latest
        ``(cycle, read_ioda output)`` for the newest cycle in the window with a
        diag file, for the latest-cycle maps (``spec.latest``). ``None``: those
        figures are skipped.
    site
        File stem for the website's radiance images (``<instrument>_<satellite>``,
        see :func:`~obs_monitor.plotting.naming.site_name`). Default ``ob_type``.
    stamp
        Text printed small in the corner of every figure, e.g. the experiment
        name, so a figure pasted into slides says where it came from.
        ``None`` (the workflow/website default) leaves figures unchanged.
    """
    result = PlotResult()
    if stacked is None:
        result.skipped += [(_describe(s), "no data in window") for s in specs]
        return result
    if "channel" in stacked.dims and stacked.sizes["channel"] == 1:
        # One channel (e.g. VIIRS AOD) is just one field: plot it like conventional data, same file names.
        stacked = stacked.isel(channel=0, drop=True)
    if "channel" not in stacked.dims:
        _plot_specs(stacked, ob_type, [s for s in specs if s.type not in CHANNEL_TYPES], output_dir, latest, result,
                    stamp=stamp)
        result.skipped += [(_describe(s), "needs a multi-channel obs space") for s in specs if s.type in CHANNEL_TYPES]
        return result

    # Radiances: each figure once per channel, plus the website's sensor-page images.
    have = [int(c) for c in stacked["channel"].values]
    for spec in specs:
        if spec.type in CHANNEL_TYPES:
            _plot_channel_spec(stacked, site or ob_type, spec, have, output_dir, result, stamp=stamp)
            continue
        wanted = list(spec.channels or have)
        result.skipped += [(f"{_describe(spec)} ch{c}", "channel not in the summaries")
                           for c in wanted if c not in have]
        for c in (c for c in wanted if c in have):
            _plot_specs(stacked.sel(channel=c, drop=True), channel_label(ob_type, c), [spec], output_dir,
                        latest, result, channel=c, stamp=stamp)
    return result


def _plot_specs(stacked: xr.Dataset, ob_type: str, specs: Sequence[FigureSpec], output_dir: str | Path,
                latest: tuple[datetime, xr.Dataset] | None, result: PlotResult, channel: int | None = None,
                stamp: str | None = None) -> None:
    """Summary and latest-cycle figures for one set of fields: no channels, or one channel of a radiance."""
    variable = stacked.attrs.get("variable", "")
    points: dict[str, xr.Dataset] = {}
    for spec in specs:
        desc = _describe(spec)
        if spec.latest and latest is None:
            result.skipped.append((desc, "no diag file in the window for the latest-cycle maps"))
            continue
        try:
            if spec.latest:
                if spec.field not in points:
                    points[spec.field] = latest_points_dataset(latest[1], spec.field, latest[0], channel)
                ds = points[spec.field]
                stat = f"{spec.qc}_{spec.field}" if spec.type == "scatter_map" else spec.type
                fig_spec = {"field": spec.field, "qcs": list(spec.qcs), **spec.options}
                if spec.type == "scatter_map":
                    fig_spec.setdefault("title", f"{{ob_type}} {spec.qc.title()} {FIELD_LABELS[spec.field]}, "
                                                 "{cycle} ({n:,} obs)")
                    units = stacked.attrs.get("units", "")
                    fig_spec.setdefault("colorbar_label", f"{FIELD_LABELS[spec.field]} ({units})" if units
                                        else FIELD_LABELS[spec.field])
                else:
                    if len(spec.qcs) == 1:
                        default_title = f"{{ob_type}} coverage, {spec.qcs[0]} obs, {{cycle}}"
                    else:
                        default_title = f"{{ob_type}} coverage by QC ({FIELD_LABELS[spec.field]}), {{cycle}}"
                    fig_spec.setdefault("title", default_title)
            elif spec.type == "count_series":
                ds = count_series_dataset(stacked, spec.field, spec.qcs)
                stat = "count"
                fig_spec = {"field": spec.field, "qcs": list(spec.qcs), "domains": list(spec.domains or ()) or None,
                            **spec.options}
                fig_spec["title"] = spec.options.get(
                    "title", f"{{ob_type}} {{domain}} — {FIELD_LABELS[spec.field]} observation count")
            elif spec.type == "time_series":
                ds = time_series_dataset(stacked, spec.field, spec.stat, spec.qc)
                fig_spec, unknown = _time_series_figure_spec(spec, stacked)
                result.skipped += [(f"{desc} {d}", "domain not in regions.yaml") for d in unknown]
            else:
                ds = gridded_dataset(stacked, spec.field, spec.stat, spec.qc)
                fig_spec = _map_figure_spec(spec, ds, stacked)
        except KeyError as exc:
            # e.g. oman figures for a file with no oman group
            result.skipped.append((desc, str(exc)))
            continue
        except ValueError as exc:
            result.skipped.append((desc, str(exc)))
            continue
        if spec.type in ("time_series", "map_gridded"):
            stat = stat_name(spec.qc, spec.stat)
        if stamp:
            fig_spec["stamp"] = stamp
        qc = spec.qc or ",".join(spec.qcs) or None
        if spec.type in MAP_TYPES:
            jobs = _map_view_jobs(spec, fig_spec, desc, result)
        else:
            jobs = [(fig_spec, desc, None)]
        for job_spec, job_desc, view_domain in jobs:
            try:
                fig = build_figure(spec.type, ds, job_spec, ob_type, variable, stat, Path(output_dir))
                result.add(fig.save(), spec.type, variable, field=spec.field or None, stat=spec.stat or None, qc=qc,
                           channel=channel, domains=[str(d) for d in stacked["domain"].values], domain=view_domain)
                result.failed += [(f"{job_desc} -> {path.name}", err) for path, err in fig.failed]
            except Exception as exc:  # noqa: BLE001 - one bad figure must not stop the rest
                logger.exception("Figure failed: %s %s", ob_type, job_desc)
                result.failed.append((job_desc, f"{type(exc).__name__}: {exc}"))


#: Figure types drawn on a map; ``domains:`` makes one per domain, each in its own view.
MAP_TYPES = frozenset({"map_gridded", "coverage_map", "scatter_map"})


@lru_cache(maxsize=1)
def _region_boxes() -> dict:
    return {d.name: d for d in load_regions()[0]}


def _map_view_jobs(spec: FigureSpec, fig_spec: dict, desc: str, result: PlotResult) -> list[tuple[dict, str, str]]:
    """
    ``(figure spec, description, domain for the report)`` for each of the map's
    ``domains`` (default Global only). The Global map keeps the spec's own
    projection and file name. A map spec with only Global records no domain,
    so the report shows it whatever domain is picked.
    """
    domains = list(spec.domains or ("Global",))
    boxes = _region_boxes()
    jobs = []
    for name in domains:
        if name not in boxes:
            result.skipped.append((f"{desc} {name}", "domain not in regions.yaml"))
            continue
        view = view_for(boxes[name])
        job = dict(fig_spec)
        if not view.is_global:
            job.update({"projection": view.projection, "domain": view.domain, "map_domain": view.domain,
                        "figsize": view.figsize, "round_edge": view.round_edge, "axis_labels": view.axis_labels,
                        "colorbar_kwargs": dict(view.colorbar), "view_name": name})
            job["title"] = f"{job.get('title') or '{ob_type}'} · {name}"
        jobs.append((job, f"{desc} {name}" if len(domains) > 1 else desc, name if len(domains) > 1 else None))
    return jobs


def _plot_channel_spec(stacked: xr.Dataset, ob_type: str, spec: FigureSpec, have: list[int],
                       output_dir: str | Path, result: PlotResult, stamp: str | None = None) -> None:
    """One of the website's sensor-page images (channel_heatmap / channel_summary / channel_series)."""
    desc = _describe(spec)
    cycle = f"{pd.to_datetime(stacked['cycle'].values[-1]):%Y%m%d%H}"
    domain, qc = spec.options.get("domain", "Global"), spec.qc or "assimilated"
    units = stacked.attrs.get("units", "")
    variable = stacked.attrs.get("variable", "")
    jobs = []                       # (dataset, figure spec dict, description, channel)
    try:
        if spec.type == "channel_heatmap":
            diverging = spec.stat == "mean" and spec.field in ("ombg", "oman")
            title = (f"{ob_type} {spec.qc.title()} {STAT_LABELS[spec.stat]} {FIELD_LABELS[spec.field]} by channel, "
                     f"{domain}")
            label = "count" if spec.stat == "count" else (f"{FIELD_LABELS[spec.field]} ({units})" if units
                                                          else FIELD_LABELS[spec.field])
            jobs.append((channel_matrix_dataset(stacked, spec.field, spec.stat, spec.qc, domain),
                         {"diverging": diverging, "colorbar_label": label, "title": title, **spec.options,
                          "filename": build_site_radiance_filename(spec.type, ob_type, cycle)}, desc, None))
        elif spec.type == "channel_summary":
            jobs.append((channel_window_dataset(stacked, qc, domain),
                         {"title": f"{ob_type} {domain}, {qc} obs, {_cycle_span(stacked)}", "qc": qc, "units": units,
                          **spec.options, "filename": build_site_radiance_filename(spec.type, ob_type, cycle)}, desc,
                         None))
        else:
            wanted = list(spec.channels or have)
            result.skipped += [(f"{desc} ch{c}", "channel not in the summaries") for c in wanted if c not in have]
            for c in (c for c in wanted if c in have):
                jobs.append((channel_series_dataset(stacked, c, qc, domain),
                             {"title": f"{ob_type} channel {c} {domain}, {qc} obs", "qc": qc, "units": units,
                              **spec.options,
                              "filename": build_site_radiance_filename(spec.type, ob_type, cycle, c)}, f"{desc} ch{c}",
                             c))
    except KeyError as exc:
        result.skipped.append((desc, str(exc)))
        return
    for ds, fig_spec, d, channel in jobs:
        if stamp:
            fig_spec["stamp"] = stamp
        try:
            fig = build_figure(spec.type, ds, fig_spec, ob_type, variable, spec.type, Path(output_dir))
            result.add(fig.save(), spec.type, variable, field=spec.field or None, stat=spec.stat or None, qc=qc,
                       channel=channel, domains=[domain])
            result.failed += [(f"{d} -> {path.name}", err) for path, err in fig.failed]
        except Exception as exc:  # noqa: BLE001 - one bad figure must not stop the rest
            logger.exception("Figure failed: %s %s", ob_type, d)
            result.failed.append((d, f"{type(exc).__name__}: {exc}"))
