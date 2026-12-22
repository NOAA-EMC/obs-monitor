"""
obs_monitor.plotting.naming
===========================

Figure file names. These are the website contract: the web pages link to
PNGs by name, so any change here breaks the site. ``tests/plotting/test_naming.py``
pins the exact names for every obs space currently on the site.

Conventions
-----------
Time series, one PNG per domain::

    {ob_type}_{variable}_{stat}_{label}_{domain}_timeseries.png
    prepbufr_adpsfc_stationPressure_assimilated_mean_ombg_Global_timeseries.png

Gridded map::

    {ob_type}_{variable}_{stat}_{label}_map.png
    prepbufr_adpsfc_stationPressure_assimilated_mean_ombg_map.png

A map for one domain other than Global (``domains:`` on the map figure, see
:mod:`~obs_monitor.plotting.map_views`) adds the domain before ``map``::

    prepbufr_adpsfc_stationPressure_assimilated_mean_ombg_NH_map.png

Count series (number of obs by QC class), one PNG per domain::

    {ob_type}_{variable}_count_{field}_{domain}_timeseries.png
    prepbufr_adpsfc_stationPressure_count_ombg_Global_timeseries.png

Latest-cycle maps (newest diag file in the window)::

    {ob_type}_{variable}_coverage_map.png
    prepbufr_adpsfc_stationPressure_coverage_map.png
    {ob_type}_{variable}_{qc}_scatter_{field}_map.png
    prepbufr_adpsfc_stationPressure_assimilated_scatter_ombg_map.png

Radiances (multi-channel obs spaces)
------------------------------------
Every figure above is made once per channel, with ``_ch<N>`` after the
obs-space label::

    atms_n20_ch7_brightnessTemperature_assimilated_mean_ombg_Global_timeseries.png

The website's sensor pages (``UIdev/ObsMon``: SummaryWrapper, TimeSeriesWrapper,
ChannelWrapper, routes ``/rad/<satellite>/<instrument>/...``) look for three
more, in the obs space's ``web_path`` folder ``rad/<instrument>/<satellite>``
(e.g. ``rad/atms/noaa-20``), named ``<instrument>_<satellite>`` (the last two
folders of ``web_path``) and the newest cycle in the window::

    atms_noaa-20_summary_2026101218.png    channel_summary
    atms_noaa-20_time_2026101218.png       channel_heatmap
    atms_noaa-20_chan_7_2026101218.png     channel_series, one per channel

``ob_type`` is the obs space's ``label`` (its ``web_name`` if set, else its name),
``stat`` is ``<qc_class>_<statistic>`` as in the old stat files, and ``label`` is
the field (``ombg``, ``oman``, ``obs``).
"""

from __future__ import annotations

import re


def _safe_stem(text: str) -> str:
    """Replace characters that are unsafe in filenames with underscores."""
    return re.sub(r"[^\w\-]", "_", text)


def stat_name(qc_class: str, stat: str) -> str:
    """``("assimilated", "mean") -> "assimilated_mean"``, the old stat-file variable name."""
    return f"{qc_class}_{stat}"


def build_timeseries_filename(ob_type: str, variable: str, stat: str, domain: str, label: str | None = None) -> str:
    """``{ob_type}_{variable}_{stat}_{label}_{domain}_timeseries.png`` (``label`` optional)."""
    parts = [ob_type, variable, stat]
    if label:
        parts.append(label)
    parts += [domain, "timeseries"]
    return "_".join(_safe_stem(p) for p in parts) + ".png"


def build_map_filename(ob_type: str, variable: str, stat: str, label: str | None = None,
                       domain: str | None = None) -> str:
    """
    ``{ob_type}_{variable}_{stat}_{label}_map.png`` (``label`` optional). A
    regional view adds its domain before ``map``: ``..._{label}_{domain}_map.png``.
    The global map (``domain`` None or ``"Global"``) keeps the original name.
    """
    parts = [ob_type, variable, stat]
    if label:
        parts.append(label)
    if domain and domain != "Global":
        parts.append(domain)
    parts.append("map")
    return "_".join(_safe_stem(p) for p in parts) + ".png"


def channel_label(ob_type: str, channel: int) -> str:
    """``("atms_n20", 7) -> "atms_n20_ch7"``: the obs-space label used for one channel's figures."""
    return f"{ob_type}_ch{channel}"


#: Website sensor-page images: figure type -> file name.
SITE_RADIANCE_NAMES = {
    "channel_summary": "{ob_type}_summary_{cycle}.png",
    "channel_heatmap": "{ob_type}_time_{cycle}.png",
    "channel_series": "{ob_type}_chan_{channel}_{cycle}.png",
}


def site_name(web_path: str | None, fallback: str) -> str:
    """``"rad/atms/noaa-20" -> "atms_noaa-20"``: the website's ``<instrument>_<satellite>`` file stem."""
    parts = [p for p in (web_path or "").split("/") if p]
    return f"{parts[-2]}_{parts[-1]}" if len(parts) >= 2 else fallback


def build_site_radiance_filename(figure_type: str, ob_type: str, cycle: str, channel: int | None = None) -> str:
    """File name the website's sensor pages load, e.g. ``atms_n20_chan_7_2026101218.png``."""
    return SITE_RADIANCE_NAMES[figure_type].format(ob_type=_safe_stem(ob_type), cycle=cycle, channel=channel)
