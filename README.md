# obs-monitor
Observation Monitoring Tools and Pages

## Code Managers:
Ed Safford @EdwardSafford-NOAA
Cory Martin @CoryMartin-NOAA
Kevin Dougherty @KevinDougherty-NOAA

## Documentation:
[Wiki](https://github.com/NOAA-EMC/obs-monitor/wiki)

## Running obs-monitor on your own experiment
`obs-monitor-exp` makes the obs-monitor figures (O-F and O-A time series by region, and gridded maps) from
your experiment's IODA diag files. It uses the same code as the operational run, so the numbers and figures
match what's on the website.

### 1. Set up (once per shell)
On ursa:
```bash
cd /path/to/obs-monitor                      # your clone
module purge
module use $PWD/modulefiles
module load obs-monitor/ursa                 # hera / orion / hercules / wcoss2 also have modulefiles
export PYTHONPATH=$PWD/src:$PYTHONPATH
```
Anywhere else: `pip install -r requirements.txt` in a Python 3.10+ environment, then the same `PYTHONPATH`.
(If obs-monitor is pip-installed, `obs-monitor-exp` is the same as `python -m obs_monitor.pipelines.experiment`.)

### 2. Point it at your diag files
The files must be IODA diag files (`ombg`, `oman`, `EffectiveQC*` groups), one per obs space per cycle,
named with the obs space and cycle. The default name is the one GDAS writes:

```
/scratch/$USER/myexpt/diags/
    diag_prepbufr_adpsfc_2026100100.nc
    diag_prepbufr_adpsfc_2026100106.nc
    diag_prepbufr_adpupa_2026100100.nc
    ...
```

If yours are inside the global-workflow tarballs, extract them first, e.g.
`tar -xzf gdas.t00z.atmos_analysis.ioda_hofx.tar.gz -C /scratch/$USER/myexpt/diags`.

### 3. Run
```bash
python -m obs_monitor.pipelines.experiment \
    --input  /scratch/$USER/myexpt/diags \
    --start  2026100100 \
    --end    2026100518 \
    --output /scratch/$USER/myexpt/obsmon
```
It finds every configured obs space with files between `--start` and `--end` and makes its figures.
At the end the log lists each obs space with its status, cycles found and figures written, and prints
where the report is:
```
Report: /scratch/$USER/myexpt/obsmon/obsmon_report.html
  (one file: copy it anywhere (scp, WinSCP, ...) and double-click it)
```

### 4. Look at the report
`obsmon_report.html` is one file with every figure in it. Copy it to your computer and double-click it:
it opens in your browser, with no web server or internet needed. Run `scp` **on your computer**, not on
the HPC:
```bash
# On the NOAA network or VPN: straight from the data transfer node (dtn-ursa, dtn-hera, ...)
scp First.Last@dtn-ursa.fairmont.rdhpcs.noaa.gov:/scratch/First.Last/myexpt/obsmon/obsmon_report.html .

# From anywhere: through your SSH tunnel. Log in to the HPC as usual and note the
# "Local port XXXXX forwarded" line, then in a second terminal on your computer:
scp -P XXXXX First.Last@localhost:/scratch/First.Last/myexpt/obsmon/obsmon_report.html .
```
In WinSCP, connect to the same host (or `localhost` and your port) and drag the file over. On Windows,
PowerShell has `scp` built in. (Write the HPC path out in full: `$USER` would be your computer's user name.)
At the top, a table shows each obs space's status and any missing cycles. Below it, dropdowns pick the obs
space, variable, channel (radiances) and domain, and the figures follow in the order most people check
an experiment: counts, O-F / O-A over time, window maps, the newest cycle. The domain dropdown switches the
window maps too: NH and SH are drawn polar stereographic, CONUS Lambert conformal, each zoomed to that
domain's box from `regions.yaml` (set with `domains:` on a map figure). Click a figure to enlarge it
(arrow keys step through them), and **Save** under it downloads the PNG for slides. Every figure has the
experiment name and cycle window in its corner, so it still says where it came from in a slide.

Name the experiment with `--name` (default: the experiment folder's name). The file holds every figure,
stored with a 256-colour palette: about half the size of the PNGs together, with no visible difference
(the PNGs in the output folder are untouched). A longer window doesn't make it bigger, more obs spaces,
channels and map domains do. If it still gets too big to copy easily, `--linked` writes a small page that
links to the PNGs instead (it then has to stay in the output folder, e.g. on a web server).

To rebuild the report for an output folder, e.g. with another name:
`python -m obs_monitor.pipelines.report /scratch/$USER/myexpt/obsmon --name my_expt`
(add `--original-pngs` to embed the PNGs byte for byte).

### 5. Other output
```
/scratch/$USER/myexpt/obsmon/
    obsmon_report.html        the report above
    prepbufr_adpsfc_stationPressure_assimilated_mean_ombg_Global_timeseries.png
    prepbufr_adpsfc_stationPressure_assimilated_mean_ombg_map.png
    ...
    obsmon_status.json        ok / partial / no_data / failed for each obs space, with any missing cycles
    summaries/diags-46fd7765333d/
                              per-cycle statistics cache, one folder per input: the input folder's name
                              plus a short id, so two inputs never share one (input.json gives the full path)
```
Missing cycles show as gaps in the time series. Re-running, or extending `--end`, only reads the new
cycles. Each input gets its own cache folder, so cached statistics from two experiments are never mixed.
Still, use one `--output` folder per experiment: the figures and status file at the top are replaced by
the next run there.

### Options
| Option | What it does |
|---|---|
| `--input DIR` | Folder with the diag files (required) |
| `--start`, `--end YYYYMMDDHH` | First and last cycle (required) |
| `--output DIR` | Where figures, status and cache go (required) |
| `--interval HOURS` | Hours between cycles (default 6) |
| `--pattern NAME` | File name under `--input`, with `{obs_space}` and `{cycle:<strftime>}`. Default `diag_{obs_space}_{cycle:%Y%m%d%H}.nc`. Sub-folders work: `"{cycle:%Y%m%d%H}/diag_{obs_space}_{cycle:%Y%m%d%H}.nc"` |
| `--obs-space NAME ...` | Only these obs spaces, separated by spaces or commas: `--obs-space prepbufr_adpsfc prepbufr_adpupa` or `--obs-space prepbufr_adpsfc,prepbufr_adpupa` |
| `--obs-space-config YAML` | Your own obs-space definitions, for obs spaces not in `src/obs_monitor/config/yaml/obs_spaces/` (same format) |
| `--name NAME` | Experiment name for the report and the corner of each figure (default: the experiment folder's name, i.e. the folder above `--input` if that is just called `diags`) |
| `--linked` | Report links to the PNGs instead of holding them: a small file that has to stay in `--output` |
| `--no-report` | Don't write `obsmon_report.html` |
| `--config YAML` | Everything above from a run YAML instead (format in `src/obs_monitor/config/run_config.py`). Only `--name`, `--linked` and `--no-report` can be added to it |

Example run YAML:
```yaml
cycles: {start: 2026100100, end: 2026100518, interval_hours: 6}
source: {type: glob, template: /scratch/me/myexpt/diags/diag_{obs_space}_{cycle:%Y%m%d%H}.nc}
obs_spaces: [prepbufr_adpsfc, prepbufr_adpupa]      # or: all
output_dir: /scratch/me/myexpt/obsmon
work_dir: /scratch/me/myexpt/obsmon/work
report: {name: myexpt}                              # optional; also linked: true, or report: false
```

`source` says where the diag files are. There are two types:
- **`type: glob`**: the files are already on disk. `template` is the full path to one file, with
  `{obs_space}` and `{cycle:<strftime>}` filled in for each obs space and cycle. This is the same as
  `--input` + `--pattern` on the command line. (A "glob" is a wildcard file match: obs-monitor swaps
  `{obs_space}` for `*` to find every obs space with a file for each cycle.) Your files are only read.
- **`type: com`**: the files are still in the global-workflow tarballs. Give `comroot` (and `run` if
  it isn't `gdas`). obs-monitor finds
  `<comroot>/gdas.YYYYMMDD/HH/analysis/<component>/gdas.tHHz.<component>_analysis.ioda_hofx.tar.gz`
  for each cycle, extracts only the diag files it needs into `work_dir`, and removes them at the end
  (`keep_work: true` keeps them). No need to untar anything yourself. Only available with `--config`.

  ```yaml
  source: {type: com, comroot: /scratch/me/COMROOT/myexpt}
  ```

### If something goes wrong
| Exit status / message | Meaning |
|---|---|
| 0 | Figures were written. Check `obsmon_status.json` for anything `partial` or `failed` |
| 1, "No files for any configured obs space matched ..." | Nothing matched `--input` + `--pattern` in the window. Check the folder, the file names and the dates |
| 1, "No figures were produced" | Files were found but none could be read or plotted. The log names each obs space's error |
| 2 | Bad option or config, explained on the last log line (unknown obs space, bad `--pattern`, can't write to `--output`, ...) |
| "Found files for obs spaces with no configuration, skipped: ..." | Those obs spaces need an entry in `--obs-space-config` |

Your diag files are never modified or deleted.
