# Pointing it at your data

[Docs home](README.md)

obs-monitor needs the **diag files** JEDI writes during the analysis: one file per obs space per cycle,
holding each observation with its O-F, O-A and QC flag. In global-workflow they are in each cycle's
`gdas.tHHz.atmos_analysis.ioda_hofx.tar.gz`.

## Tarballs in your experiment's COMROOT

This is the usual case, and the one in the [Quick start](quick-start.md). It needs a run YAML:

```yaml
source:
  type: com
  comroot: /scratch3/NCEPDEV/da/$USER/COMROOT/myexpt
```

obs-monitor looks for
`<comroot>/gdas.YYYYMMDD/HH/analysis/atmos/gdas.tHHz.atmos_analysis.ioda_hofx.tar.gz` for each cycle,
extracts only the diag files it needs into `work_dir`, and removes them at the end.

- For a `gfs` run instead of `gdas`, add `run: gfs`.
- To keep the extracted files, add `keep_work: true` at the top level of the YAML (not under `source`).
- A missing tarball is a missing cycle: the run carries on and the cycle shows as a gap.

## Diag files already on disk

If the diag files are plain files in one folder, named the GDAS way:

```
/scratch3/NCEPDEV/da/First.Last/myexpt/diags/
    diag_prepbufr_adpsfc_2026100100.nc
    diag_prepbufr_adpsfc_2026100106.nc
    diag_radiance_atms_n20_2026100100.nc
    ...
```

you can skip the YAML and give everything on the command line:

```bash
python -m obs_monitor.pipelines.experiment \
    --input  /scratch3/NCEPDEV/da/$USER/myexpt/diags \
    --start  2026100100 \
    --end    2026100518 \
    --output /scratch3/NCEPDEV/da/$USER/obsmon/myexpt
```

It runs every obs space it has a configuration for and finds files for. Add
`--obs-space prepbufr_adpsfc radiance_atms_n20` to run only some.

## Files with other names, or in folders by date

`--pattern` is the file name under `--input`, with `{obs_space}` and `{cycle:...}` where the obs space and
date go. The date uses Python's `strftime` codes (`%Y%m%d%H` is `2026100100`). The default is
`diag_{obs_space}_{cycle:%Y%m%d%H}.nc`. Some examples:

| Your files look like | `--pattern` |
|---|---|
| `diags/2026100100/diag_prepbufr_adpsfc_2026100100.nc` | `"{cycle:%Y%m%d%H}/diag_{obs_space}_{cycle:%Y%m%d%H}.nc"` |
| `diags/gdas.20261001/00/analysis/atmos/diag_prepbufr_adpsfc_2026100100.nc` | `"gdas.{cycle:%Y%m%d}/{cycle:%H}/analysis/atmos/diag_{obs_space}_{cycle:%Y%m%d%H}.nc"` |
| `diags/prepbufr_adpsfc.2026100100.nc4` | `"{obs_space}.{cycle:%Y%m%d%H}.nc4"` |

Keep the quotes, so the shell leaves the braces alone. Your files are read where they are, so there's
no need to copy them into one folder first. (Copying also makes obs-monitor reread every cycle on the
next run, because the copies look like new files.)

In a run YAML, the same thing is a `glob` source, with the full path to one file:

```yaml
source:
  type: glob
  template: /scratch3/NCEPDEV/da/$USER/myexpt/diags/{cycle:%Y%m%d%H}/diag_{obs_space}_{cycle:%Y%m%d%H}.nc
```

## Choosing the cycles

On the command line: `--start`, `--end`, and `--interval` if your cycles aren't 6 hours apart.

In a run YAML, either a start and end, or the last cycle and how many before it:

```yaml
cycles: {start: 2026100100, end: 2026100518}                  # interval_hours: 6 is the default
cycles: {end: 2026100518, n_cycles: 20, interval_hours: 6}     # the 20 cycles up to 2026100518
```
