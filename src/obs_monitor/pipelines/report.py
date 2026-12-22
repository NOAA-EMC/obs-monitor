"""
obs_monitor.pipelines.report
============================

One HTML file with every figure of a run, for people to look at without a
web server::

    obsmon_report.html      # next to obsmon_status.json in the output folder

Copy it anywhere (scp, WinSCP, Globus, email, chat) and double-click it: it
opens in any browser, offline. The figures are embedded in the file, and the
dropdowns (obs space, variable, channel, domain) and the click-to-enlarge
view are plain JavaScript inside it. Nothing is loaded from the internet.

``obs-monitor-exp`` writes it at the end of every run. To rebuild it for an
output folder (e.g. one made before reports existed, or with another name)::

    python -m obs_monitor.pipelines.report /path/to/output --name my_expt

What goes in
------------
Everything comes from ``obsmon_status.json``: the status of each obs space,
and ``figure_details``, which says what each figure shows (type, variable,
channel, domain, ...). Nothing is guessed from file names. A figure listed
there but no longer on disk is left out and counted in the log.

Figures are grouped in the order people check an experiment: counts, then
O-F / O-A statistics over time, then window maps, then the newest-cycle maps,
then the radiance sensor-page images.

Size
----
Figures are embedded with a 256-colour palette (:func:`compact_png`): our
figures are flat colours, lines and text, so this takes them to about 40% of
their size with no visible difference (the colour scales keep their smooth
look). Same pixels count, still PNG, so **Save** and pasting into slides work
as before. The PNGs in the output folder are untouched.
``--original-pngs`` embeds them byte for byte instead.

Embedding base64 adds 1/3, so a report is about half the size of the PNGs
together. If it passes :data:`LARGE_REPORT_BYTES`, a warning suggests
``--linked``, which writes a small page that links to the PNGs next to it
instead (for a web server, or for viewing in place). A linked report only
works while it stays in the output folder.

A longer window doesn't make a bigger report: it is the same figures with
more points. The number of obs spaces, variables, channels and map domains
is what counts.
"""

from __future__ import annotations

import argparse
import base64
import html
import io
import json
import logging
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Mapping, Sequence

logger = logging.getLogger("obs_monitor.report")

REPORT_FILE = "obsmon_report.html"
TEMPLATE = Path(__file__).with_name("report_template.html")
STATUS_FILE = "obsmon_status.json"

#: Above this size (embedded), the log suggests ``--linked``.
LARGE_REPORT_BYTES = 150 * 1024 * 1024
#: Threads for compressing figures (Pillow and zlib release the GIL). Capped to be gentle on shared login nodes.
COMPACT_THREADS = max(1, min(8, os.cpu_count() or 1))

#: (key, heading), in the order they appear in the report.
GROUPS: tuple[tuple[str, str], ...] = (
    ("counts", "Counts"),
    ("stats", "O-F / O-A over time"),
    ("maps", "Window maps"),
    ("latest", "Newest cycle"),
    ("sensor", "Sensor pages"),
    ("other", "Other figures"),
)
TYPE_GROUP = {
    "count_series": "counts",
    "time_series": "stats",
    "map_gridded": "maps",
    "coverage_map": "latest",
    "scatter_map": "latest",
    "channel_summary": "sensor",
    "channel_heatmap": "sensor",
    "channel_series": "sensor",
}
_TYPE_ORDER = list(TYPE_GROUP)
_FIELD_ORDER = ["ombg", "oman", "obs"]
_STAT_ORDER = ["count", "mean", "rms", "std"]
FIELD_LABELS = {"ombg": "O-F", "oman": "O-A", "obs": "Obs"}
STAT_LABELS = {"mean": "mean", "rms": "RMS", "std": "std dev", "count": "count"}


def compact_png(data: bytes) -> bytes:
    """
    The PNG re-saved with a 256-colour palette (median cut), if that's smaller.
    Figures with see-through pixels, and anything Pillow can't read, are
    returned unchanged.
    """
    try:
        from PIL import Image
        with Image.open(io.BytesIO(data)) as im:
            im.load()
            if "A" in im.getbands() and im.getchannel("A").getextrema()[0] < 255:
                return data
            small = im.convert("RGB").quantize(256, method=Image.Quantize.MEDIANCUT)
            out = io.BytesIO()
            small.save(out, "PNG", compress_level=9)
        return out.getvalue() if out.tell() < len(data) else data
    except Exception:  # noqa: BLE001 - never lose a figure over compression
        return data


def caption(d: Mapping) -> str:
    """A short description of one figure, from its entry in ``figure_details``."""
    t = d.get("type")
    fld = FIELD_LABELS.get(d.get("field") or "", d.get("field") or "")
    stat = STAT_LABELS.get(d.get("stat") or "", d.get("stat") or "")
    qc = d.get("qc") or ""
    dom = f" · {d['domain']}" if d.get("domain") else ""
    if t == "count_series":
        return f"Observation counts by QC class{dom}"
    if t == "time_series":
        return f"{fld} {stat}, {qc}{dom}"
    if t == "map_gridded":
        return f"{fld} {stat} map, {qc}, whole window{dom}"
    if t == "coverage_map":
        return f"Coverage, {qc.replace(',', ', ')}, newest cycle{dom}"
    if t == "scatter_map":
        return f"{fld} at each ob, {qc}, newest cycle{dom}"
    if t == "channel_summary":
        return "All channels: count and mean O-F / O-A over the window"
    if t == "channel_heatmap":
        return f"Channel × cycle {fld} {stat}, {qc}"
    if t == "channel_series":
        return f"Channel {d.get('channel')}: counts, O-F / O-A and std over time"
    return " ".join(p for p in (t, fld, stat, qc) if p) or "figure"


def _sort_key(d: Mapping, domains: Sequence[str]) -> tuple:
    def pos(seq, v):
        return seq.index(v) if v in seq else len(seq)
    return (pos(_TYPE_ORDER, d.get("type")), pos(_FIELD_ORDER, d.get("field")), pos(_STAT_ORDER, d.get("stat")),
            d.get("qc") or "", pos(list(domains), d.get("domain")), d.get("path", ""))


def _domain_order(found: set[str]) -> list[str]:
    """Global first, then the rest in regions.yaml order (or alphabetically if unknown)."""
    try:
        from obs_monitor.stats import load_regions
        known = [d.name for d in load_regions()[0]]
    except Exception:  # noqa: BLE001 - ordering only
        known = []
    rest = [d for d in known if d in found and d != "Global"] + sorted(found - set(known) - {"Global"})
    return (["Global"] if "Global" in found else []) + rest


def collect(status: Mapping, output_dir: Path, linked: bool = False,
            compact: bool = True) -> tuple[list[dict], int, int]:
    """
    The figures for the report, sorted: ``(figures, bytes of PNG on disk, listed but missing)``.
    Embedded figures go through :func:`compact_png` unless ``compact`` is False.
    Each figure dict has ``obs``, ``var``, ``ch``, ``dom``, ``group``, ``cap``,
    ``file`` (name to save as) and ``src`` (data URI, or relative path when
    ``linked``).
    """
    figs, size, missing = [], 0, 0
    domains = _domain_order({d["domain"] for s in status.get("obs_spaces", [])
                             for d in s.get("figure_details") or [] if d.get("domain")})
    root = Path(output_dir).resolve()
    paths = []
    for st in status.get("obs_spaces", []):
        details = st.get("figure_details") or []
        for d in sorted(details, key=lambda d: _sort_key(d, domains)):
            rel = str(d.get("path") or "")
            path = (root / rel).resolve()
            if not rel.endswith(".png") or root not in path.parents or not path.is_file():
                missing += 1
                continue
            size += path.stat().st_size
            paths.append(path)
            figs.append({"obs": st["obs_space"], "var": d.get("variable") or "", "ch": d.get("channel"),
                         "dom": d.get("domain"), "group": TYPE_GROUP.get(d.get("type"), "other"),
                         "cap": caption(d), "file": path.name, "src": Path(rel).as_posix()})
    if not linked:
        def embed(path: Path) -> str:
            data = path.read_bytes()
            data = compact_png(data) if compact else data
            return "data:image/png;base64," + base64.b64encode(data).decode()
        with ThreadPoolExecutor(COMPACT_THREADS) as pool:
            for fig, src in zip(figs, pool.map(embed, paths)):
                fig["src"] = src
    return figs, size, missing


def _status_rows(status: Mapping) -> list[dict]:
    rows = []
    for s in status.get("obs_spaces", []):
        stale = s.get("stale_cycles") or {}
        unreadable = s.get("unreadable_cycles") or {}
        missing = [f"{c} ({stale[c]})" if c in stale else f"{c} (unreadable)" if c in unreadable else c
                   for c in s.get("missing_cycles") or []]
        rows.append({"obs": s.get("obs_space"), "status": s.get("status"),
                     "cycles": f"{s.get('cycles_with_data', 0)}/{s.get('cycles_expected', 0)}",
                     "missing": missing, "figures": s.get("figures_written", 0),
                     "failed": list(s.get("figures_failed") or []), "error": s.get("error")})
    return rows


def build_html(status: Mapping, figs: list[dict], name: str) -> str:
    cycles = list(status.get("cycles") or [])
    window = f"{cycles[0]}–{cycles[-1]}" if cycles else ""
    data = {"name": name, "window": window, "n_cycles": len(cycles), "written": status.get("written_at", ""),
            "summary": status.get("summary", ""), "status": _status_rows(status), "figs": figs,
            "groups": [list(g) for g in GROUPS]}
    blob = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    title = html.escape(f"{name} · obs-monitor report" if name else "obs-monitor report")
    return TEMPLATE.read_text(encoding="utf-8").replace("__TITLE__", title).replace("__DATA__", blob)


def write_report(output_dir: str | Path, status: Mapping | None = None, *, name: str | None = None,
                 linked: bool = False, compact: bool = True) -> Path:
    """
    Write ``obsmon_report.html`` into ``output_dir`` and return its path.
    ``status`` is a run's status (``RunResult.to_dict()``); by default it is
    read from ``obsmon_status.json`` in ``output_dir``. ``name`` labels the
    report (default: the output folder's name). ``compact=False`` embeds the
    PNGs byte for byte (see "Size" above).
    """
    output_dir = Path(output_dir)
    if status is None:
        status = json.loads((output_dir / STATUS_FILE).read_text())
    figs, size, missing = collect(status, output_dir, linked, compact)
    if missing:
        logger.warning("Report: %d figure(s) listed in the status are not on disk and were left out", missing)
    name = name or output_dir.resolve().name
    page = build_html(status, figs, name)
    path = output_dir / REPORT_FILE
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(page, encoding="utf-8")
    tmp.replace(path)
    mb = path.stat().st_size / 1024 ** 2
    how = " (links to the PNGs)" if linked else f" (figures {size / 1024 ** 2:.1f} MB on disk)"
    logger.info("Report: %d figures, %.1f MB%s", len(figs), mb, how)
    if not linked and path.stat().st_size > LARGE_REPORT_BYTES:
        logger.warning("Report is %.0f MB. If that is too big to copy easily, use --linked for a small page "
                       "that links to the PNGs (it then has to stay in %s).", mb, output_dir)
    return path


def main(argv: Sequence[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    p = argparse.ArgumentParser(prog="python -m obs_monitor.pipelines.report",
                                description="(Re)build obsmon_report.html for an obs-monitor output folder.")
    p.add_argument("output", metavar="DIR", help="Output folder with obsmon_status.json and the figures.")
    p.add_argument("--name", help="Experiment name shown in the report (default: the folder's name).")
    p.add_argument("--linked", action="store_true",
                   help="Link to the PNGs instead of embedding them (small file, must stay in DIR).")
    p.add_argument("--original-pngs", action="store_true",
                   help="Embed the PNGs byte for byte instead of with a 256-colour palette (about 2.5x bigger).")
    args = p.parse_args(argv)
    folder = Path(args.output).expanduser().resolve()
    if not (folder / STATUS_FILE).is_file():
        logger.error("%s has no %s: not an obs-monitor output folder?", folder, STATUS_FILE)
        return 2
    try:
        path = write_report(folder, name=args.name, linked=args.linked, compact=not args.original_pngs)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        logger.error("Could not write the report: %s", exc)
        return 1
    print(f"Report: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
