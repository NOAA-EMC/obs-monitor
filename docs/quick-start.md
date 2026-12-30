# Quick start

[Docs home](README.md)

In a few short steps, you can create a summary report using your experiement diag files. This assumes
your experiment was run with global-workflow, so its diag files are in tarballs under its COMROOT.
(Diag files already on disk? See [Pointing it at your data](your-data.md#diag-files-already-on-disk).)

## 1. Set up

Do [Set up on ursa](setup-ursa.md) first, once. Then in each new shell:

```bash
cd /scratch3/NCEPDEV/da/$USER/obs-monitor
module use $PWD/modulefiles
module load obs-monitor/ursa
export PYTHONPATH=$PWD/src:$PYTHONPATH
```

## 2. Describe your run

Save this as `myexpt.yaml` and change the four marked lines:

```yaml
cycles: {start: 2026100100, end: 2026100518}            # first and last cycle
source:
  type: com
  comroot: /scratch3/NCEPDEV/da/$USER/COMROOT/myexpt     # your experiment's COMROOT folder
obs_spaces: [prepbufr_adpsfc, prepbufr_adpupa, prepbufr_sfcshp, radiance_atms_n20]   # what to plot
output_dir: /scratch3/NCEPDEV/da/$USER/obsmon/myexpt     # where figures and the report go
work_dir: /scratch3/NCEPDEV/da/$USER/obsmon/myexpt/work
```

`comroot` is the folder that holds your experiment's `gdas.YYYYMMDD/` directories. obs-monitor opens each
cycle's `gdas.tHHz.atmos_analysis.ioda_hofx.tar.gz`, takes out only the diag files it needs, and removes 
and cleans the untarred files. You don't need to untar anything.

`obs_spaces: all` also works, but then the log and report list every obs space obs-monitor knows,
including ones your experiment doesn't have.

## 3. Run

```bash
python -m obs_monitor.pipelines.experiment --config myexpt.yaml
```

The log ends with one line per obs space and where the report is:

```
  prepbufr_adpsfc              ok       8/8 cycles  20 figures
  ...
Report: /scratch3/NCEPDEV/da/First.Last/obsmon/myexpt/obsmon_report.html
  (one file: copy it anywhere (scp, WinSCP, ...) and double-click it)
```

`ok` means every cycle was found. `partial` means some cycles were missing (they show as gaps).
`no_data` means no files were found for that obs space. Anything else, see
[Troubleshooting](troubleshooting.md).

## 4. Open the report

Copy the report to your laptop. Run this on your laptop, not on ursa, with your own name in both
places:

```bash
scp First.Last@dtn-ursa.fairmont.rdhpcs.noaa.gov:/scratch3/NCEPDEV/da/First.Last/obsmon/myexpt/obsmon_report.html .
```

That works on the NOAA network or VPN. From anywhere else, and for WinSCP, see
[Copying the report](report.md#copying-the-report-to-your-laptop).

Double-click `obsmon_report.html`. It opens in your browser, with no internet needed. Use the dropdowns
to pick an obs space, variable, channel and domain, click a figure to enlarge it, and **Save** under a
figure to download the PNG for slides.

To add cycles as your experiment runs, change `end:` and rerun. Statistics for cycles already done are
kept, so only the new cycles' files are read. The figures and report are redrawn each time.
