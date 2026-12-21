"""
obs_monitor.pipelines.run
=========================

The shared engine: one :class:`~obs_monitor.config.RunConfig` in, figures and
a status report out. Workflow (``workflow.py``) and experiment runs
differ only in how they build the RunConfig.

For each obs space and simulated variable::

    for each expected cycle:
        cached summary that still applies?  -> use it
        diag file found?                    -> read_ioda -> reduce_cycle -> cache it (stamped)
        stale cached summary, no diag file  -> gap, listed in stale_cycles
        nothing                             -> gap
    stack_cycles -> plot_obs_space

"Still applies" means the summary's cache key matches this run: same summary
version, same obs-space/region config, and (when the diag file is here) the
same diag file. See :mod:`obs_monitor.stats.cache_check`. A stale number is
never plotted.

Failure policy: missing or unreadable data never stops the run. A cycle
that can't be read is a gap; an obs space that fails is marked ``failed``
with the reason and the others continue. Only configuration errors raise,
and they are raised when the RunConfig is built, before any work.
"""

from __future__ import annotations

import json
import logging
import traceback
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence

from obs_monitor.config import FigureSpec, ObsSpaceConfig, RunConfig, load_default_figures
from obs_monitor.io import list_simulated_variables, read_ioda
from obs_monitor.io.catalog import ComTarballLocator, Inventory, build_inventory
from obs_monitor.io.timewindow import format_cycle
from obs_monitor.plotting.naming import site_name
from obs_monitor.plotting.summary_figures import plot_obs_space
from obs_monitor.stats import cache_check, load_regions, read_summary, reduce_cycle, stack_cycles, write_summary

logger = logging.getLogger(__name__)

STATUS_FILE = "obsmon_status.json"


@dataclass
class ObsSpaceStatus:
    """
    Outcome for one obs space.

    ``status`` is one of:

    * ``ok``: data for every cycle, no figure failed (figures may be *skipped*,
      e.g. a figure type that needs a multi-channel obs space; see ``figures_skipped``)
    * ``partial``: some cycles missing/unreadable, or some figures failed
    * ``no_data``: nothing for any cycle in the window
    * ``failed``: an error stopped this obs space, or every figure failed

    ``missing_cycles`` lists every cycle that has no data in the figures, for
    any reason.

    ``stale_cycles`` explains some of those gaps. It maps a cycle to the reason
    its cached summary could not be used (e.g. ``"summary version 1, current
    2"``), for cycles where the summary was out of date and the diag file was
    no longer there to recompute it. Every cycle in it is also in
    ``missing_cycles``.

    ``figures`` lists the PNGs this run wrote, relative to the output folder.
    The next run into the same folder uses it to remove figures that run no
    longer makes.

    ``figure_details`` has one entry per figure in ``figures``, in the same
    order: its ``path`` plus what it shows (``type``, ``variable``, ``field``,
    ``stat``, ``qc``, ``channel``, ``domain``; see
    :class:`~obs_monitor.plotting.summary_figures.PlotResult`). The experiment
    report is built from it.
    """

    obs_space: str
    status: str = "ok"
    variables: list[str] = field(default_factory=list)
    cycles_with_data: int = 0
    cycles_expected: int = 0
    missing_cycles: list[str] = field(default_factory=list)
    unreadable_cycles: dict[str, str] = field(default_factory=dict)     # cycle -> error
    stale_cycles: dict[str, str] = field(default_factory=dict)          # cycle -> why the cached summary was not used
    figures_written: int = 0
    figures: list[str] = field(default_factory=list)
    figure_details: list[dict] = field(default_factory=list)
    figures_failed: list[str] = field(default_factory=list)
    figures_skipped: list[str] = field(default_factory=list)
    error: str | None = None


@dataclass
class RunResult:
    cycles: list[str]
    output_dir: str
    obs_spaces: list[ObsSpaceStatus]

    @property
    def figures_written(self) -> int:
        return sum(s.figures_written for s in self.obs_spaces)

    def summary_line(self) -> str:
        counts: dict[str, int] = {}
        for s in self.obs_spaces:
            counts[s.status] = counts.get(s.status, 0) + 1
        parts = ", ".join(f"{n} {k}" for k, n in sorted(counts.items()))
        return f"window {self.cycles[0]}-{self.cycles[-1]}: {parts}; {self.figures_written} figures"

    def to_dict(self) -> dict:
        return {"cycles": self.cycles, "output_dir": self.output_dir,
                "written_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "summary": self.summary_line(),
                "obs_spaces": [asdict(s) for s in self.obs_spaces]}


def _summaries_for_variable(rc: RunConfig, obs: ObsSpaceConfig, variable: str, inv: Inventory,
                            domains, grid, status: ObsSpaceStatus,
                            keep_read: dict | None = None) -> dict[datetime, object]:
    """
    Summary per cycle: the cached one if it still applies, else computed from
    the diag file. Unreadable and stale cycles are recorded and left out. If
    ``keep_read`` is given, the newest diag file read is left in it (for the
    latest-cycle maps).
    """
    out = {}
    for cycle in rc.cycles:
        label = format_cycle(cycle)
        cache = rc.summary_path(obs, variable, cycle)
        path = inv.path(obs.name, cycle)
        try:
            expected_key = cache_check.expected(obs, variable, domains, grid, path)
        except OSError as exc:                      # diag file vanished between inventory and now
            logger.warning("%s %s %s: cannot stat %s: %s", obs.name, variable, label, path, exc)
            path, expected_key = None, cache_check.expected(obs, variable, domains, grid, None)

        cached = read_summary(cache)
        if cached is not None:
            stale_reason = cache_check.check(cached, expected_key)
            if stale_reason is None:
                out[cycle] = cached
                continue
            if path is None:
                logger.warning("%s %s %s: cached summary not used (%s) and no diag file to recompute it",
                               obs.name, variable, label, stale_reason)
                status.stale_cycles[label] = stale_reason
                continue
            logger.info("%s %s %s: recomputing (%s)", obs.name, variable, label, stale_reason)

        if path is None:
            continue
        try:
            ds = read_ioda(path, variable, obs_space=obs.name, channels=obs.channels, group_map=obs.group_map)
            if keep_read is not None:                   # cycles go oldest -> newest: keep only the newest
                keep_read.clear()
                keep_read[cycle] = ds                   # reused by the latest-cycle maps
            s = reduce_cycle(ds, cycle, domains, grid)
        except Exception as exc:  # noqa: BLE001 - a bad file is a gap, not a crash
            logger.warning("%s %s %s: could not read/reduce %s: %s", obs.name, variable, label, path, exc)
            status.unreadable_cycles[label] = f"{type(exc).__name__}: {exc}"
            continue
        try:
            write_summary(s, cache, expected_key)
        except OSError as exc:
            logger.warning("Could not cache summary %s: %s", cache, exc)
        out[cycle] = s
    return out


def _latest_diag(rc: RunConfig, obs: ObsSpaceConfig, variable: str, inv: Inventory, already_read: dict):
    """
    ``(cycle, read_ioda output)`` for the newest cycle in the window with a
    readable diag file, or None. Reuses the file if this run just read it for
    its summary.
    """
    for cycle in reversed(rc.cycles):
        if cycle in already_read:
            return cycle, already_read[cycle]
        path = inv.path(obs.name, cycle)
        if path is None:
            continue
        try:
            return cycle, read_ioda(path, variable, obs_space=obs.name, channels=obs.channels,
                                    group_map=obs.group_map)
        except Exception as exc:  # noqa: BLE001 - fall back to the next newest cycle
            logger.warning("%s %s %s: latest-cycle maps can't read %s: %s", obs.name, variable,
                           format_cycle(cycle), path, exc)
    return None


def _run_obs_space(rc: RunConfig, obs: ObsSpaceConfig, inv: Inventory, domains, grid,
                   default_figures: Sequence[FigureSpec], stamp: str | None = None) -> ObsSpaceStatus:
    status = ObsSpaceStatus(obs.name, cycles_expected=len(rc.cycles))
    variables = list(obs.variables or [])
    if not variables:
        first = next((inv.path(obs.name, c) for c in reversed(rc.cycles) if inv.path(obs.name, c)), None)
        if first is None:
            status.status = "no_data"
            status.missing_cycles = [format_cycle(c) for c in rc.cycles]
            return status
        variables = list_simulated_variables(first)
    status.variables = variables

    specs = obs.figures or default_figures
    wants_latest = any(s.latest for s in specs)
    have: set[datetime] = set()
    for variable in variables:
        newest_read: dict = {}
        summaries = _summaries_for_variable(rc, obs, variable, inv, domains, grid, status,
                                            keep_read=newest_read if wants_latest else None)
        have |= set(summaries)
        stacked = stack_cycles(summaries, rc.cycles)
        latest = None
        if wants_latest and stacked is not None:
            latest = _latest_diag(rc, obs, variable, inv, newest_read)
        out_dir = rc.output_dir / obs.web_path if obs.web_path else rc.output_dir
        result = plot_obs_space(stacked, obs.label, specs, out_dir, latest=latest,
                                site=site_name(obs.web_path, obs.label), stamp=stamp)
        status.figures_written += len(result.written)
        status.figures += [_relative(p, rc.output_dir) for p in result.written]
        status.figure_details += [{"path": _relative(p, rc.output_dir), **d}
                                  for p, d in zip(result.written, result.details)]
        status.figures_failed += [f"{variable}: {d}: {e}" for d, e in result.failed]
        status.figures_skipped += [f"{variable}: {d}: {e}" for d, e in result.skipped]

    status.cycles_with_data = len(have)
    status.missing_cycles = [format_cycle(c) for c in rc.cycles if c not in have]
    if not have:
        status.status = "no_data"
    elif status.figures_written == 0 and status.figures_failed:
        status.status = "failed"
        status.error = "no figures could be written"
    elif status.missing_cycles or status.figures_failed:
        status.status = "partial"
    return status


def _relative(path: Path, root: Path) -> str:
    try:
        return str(Path(path).resolve().relative_to(Path(root).resolve()))
    except ValueError:
        return str(path)


def _previous_figures(output_dir: Path) -> dict[str, list[str]]:
    """``{obs space: [figure, ...]}`` from the last run's status file in ``output_dir``, if there is one."""
    try:
        old = json.loads((output_dir / STATUS_FILE).read_text())
        return {s["obs_space"]: list(s.get("figures") or []) for s in old["obs_spaces"]}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def remove_old_figures(output_dir: Path, previous: dict[str, list[str]], statuses: Sequence["ObsSpaceStatus"]) -> int:
    """
    Remove figures the last run into ``output_dir`` wrote for these obs spaces
    and this run didn't, so the folder never shows a figure this run couldn't
    make (e.g. every cycle's summary went stale). Only PNGs the last run's
    status file lists, inside ``output_dir`` and not symlinks, are touched;
    obs spaces this run didn't include are left alone.
    """
    root = output_dir.resolve()
    removed = 0
    for st in statuses:
        keep = set(st.figures)
        for rel in previous.get(st.obs_space, []):
            if rel in keep or not isinstance(rel, str) or not rel.endswith(".png"):
                continue
            path = output_dir / rel
            if path.is_symlink() or not path.is_file() or root not in path.resolve().parents:
                continue
            path.unlink()
            removed += 1
            logger.info("%s: removed %s (not made by this run)", st.obs_space, rel)
    return removed


def run_window(rc: RunConfig, *, default_figures: Sequence[FigureSpec] | None = None,
               write_status: bool = True, stamp: str | None = None) -> RunResult:
    """
    Make every figure for every obs space in ``rc`` and (by default) write
    ``obsmon_status.json`` to ``rc.output_dir``. Never raises for data problems.

    When it writes the status file it also removes figures that the previous
    run into the same folder made for these obs spaces and this run didn't
    (see :func:`remove_old_figures`), so a rerun never leaves out-of-date PNGs.

    ``stamp`` (e.g. the experiment name) is printed small in the corner of
    every figure. The workflow leaves it unset, so the website's images don't
    change.
    """
    domains, grid = load_regions()
    default_figures = default_figures or load_default_figures()
    rc.output_dir.mkdir(parents=True, exist_ok=True)
    previous = _previous_figures(rc.output_dir) if write_status else {}
    inv = build_inventory(rc.locators, list(rc.cycles), rc.obs_space_names)

    statuses = []
    for obs in rc.obs_spaces:
        try:
            st = _run_obs_space(rc, obs, inv, domains, grid, default_figures, stamp=stamp)
        except Exception as exc:  # noqa: BLE001 - isolate obs spaces from each other
            logger.error("%s failed:\n%s", obs.name, traceback.format_exc())
            st = ObsSpaceStatus(obs.name, status="failed", cycles_expected=len(rc.cycles),
                                error=f"{type(exc).__name__}: {exc}")
        logger.info("%s: %s (%d/%d cycles, %d figures)", obs.name, st.status, st.cycles_with_data,
                    st.cycles_expected, st.figures_written)
        statuses.append(st)

    result = RunResult([format_cycle(c) for c in rc.cycles], str(rc.output_dir), statuses)
    logger.info(result.summary_line())
    if write_status:
        removed = remove_old_figures(rc.output_dir, previous, statuses)
        if removed:
            logger.info("Removed %d figure(s) from the last run that this run didn't make", removed)
        path = rc.output_dir / STATUS_FILE
        path.write_text(json.dumps(result.to_dict(), indent=2))
        logger.info("Status written to %s", path)
    if not rc.keep_work:
        # Only files a tarball locator extracted in this run are removed; never whole folders,
        # and never glob inputs (they are the user's files).
        tar_locators = {id(loc): loc for loc in rc.locators.values() if isinstance(loc, ComTarballLocator)}
        removed = sum(loc.cleanup() for loc in tar_locators.values())
        if removed:
            logger.info("Removed %d extracted diag file(s)", removed)
    return result
