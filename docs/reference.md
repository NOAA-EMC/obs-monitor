# Reference

[Docs home](README.md)

## Command-line options

`python -m obs_monitor.pipelines.experiment [options]`

| Option | What it does |
|---|---|
| `--config YAML` | Read everything from a [run YAML](#run-yaml). Only `--name`, `--linked` and `--no-report` can be added |
| `--input DIR` | Folder with the diag files |
| `--pattern NAME` | File name under `--input`, with `{obs_space}` and `{cycle:<strftime>}`. Default `diag_{obs_space}_{cycle:%Y%m%d%H}.nc`. Can include sub-folders |
| `--start YYYYMMDDHH` | First cycle |
| `--end YYYYMMDDHH` | Last cycle |
| `--interval HOURS` | Hours between cycles (default 6) |
| `--output DIR` | Where figures, status, summaries and the report go |
| `--obs-space NAME ...` | Only these obs spaces, separated by spaces or commas (default: every configured obs space with files) |
| `--obs-space-config YAML ...` | Your own obs-space file(s) or folder(s), for obs spaces obs-monitor doesn't ship |
| `--name NAME` | Experiment name in the report and the corner of each figure (default: the experiment folder's name) |
| `--linked` | Report links to the PNGs instead of holding them |
| `--no-report` | Don't write the report |

Without `--config`, `--input`, `--start`, `--end` and `--output` are required.

## Run YAML

```yaml
cycles: {start: 2026100100, end: 2026100518, interval_hours: 6}
source:
  type: com
  comroot: /scratch3/NCEPDEV/da/$USER/COMROOT/myexpt
obs_spaces: [prepbufr_adpsfc, radiance_atms_n20]
output_dir: /scratch3/NCEPDEV/da/$USER/obsmon/myexpt
work_dir: /scratch3/NCEPDEV/da/$USER/obsmon/myexpt/work
```

| Key | Required | What it is |
|---|---|---|
| `cycles` | yes | `{start, end}` or `{end, n_cycles}`, plus optional `interval_hours` (default 6) |
| `source` | yes | Where the diag files are: `type: com` or `type: glob` (below) |
| `obs_spaces` | yes | A list of obs space names, or `all` |
| `output_dir` | yes | Where figures, status, summaries and the report go |
| `work_dir` | yes | Scratch folder for files extracted from tarballs |
| `keep_work` | no | `true` keeps the extracted diag files (default `false`) |
| `obs_space_config` | no | Your own obs-space file or folder, or a list of them |
| `report` | no | `{name: ..., linked: true/false}`, or `false` for no report |
| `summary_template` | no | Where to keep the per-cycle statistics (default under `output_dir/summaries`) |

Paths must be absolute. `$USER`, other environment variables and `~` are filled in.

**`source`, type `com`** (global-workflow tarballs):

| Key | What it is |
|---|---|
| `comroot` | Folder holding your experiment's `gdas.YYYYMMDD` folders (required) |
| `run` | `gdas` (default) or `gfs` |
| `tarball_template`, `member_template` | Only for tarballs laid out differently from global-workflow |

**`source`, type `glob`** (files on disk):

| Key | What it is |
|---|---|
| `template` | Full path to one file, with `{obs_space}` and `{cycle:<strftime>}` (required) |

## Rebuilding the report

`python -m obs_monitor.pipelines.report DIR [options]`, where `DIR` is a run's output folder.

| Option | What it does |
|---|---|
| `--name NAME` | Experiment name (default: the folder's name) |
| `--linked` | Link to the PNGs instead of holding them |
| `--original-pngs` | Store the figures exactly as saved, without the colour reduction |

## Exit status

| Status | Meaning |
|---|---|
| 0 | Figures were written. Check the status table for anything `partial` or `failed` |
| 1 | No files matched, or no figures could be made. The log says which |
| 2 | Bad option or config, explained on the last log line |

## Settings files in obs-monitor

| File | What's in it |
|---|---|
| `src/obs_monitor/config/yaml/obs_spaces/*.yaml` | Each obs space's settings, with every allowed key described at the top |
| `src/obs_monitor/config/yaml/figures.yaml` | The default figures, with every figure type and option described at the top |
| `src/obs_monitor/config/yaml/regions.yaml` | The domains (Global, NH, SH, CONUS, ...) |
