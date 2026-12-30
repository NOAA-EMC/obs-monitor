# The report

[Docs home](README.md)

Every run ends by writing `obsmon_report.html` in the output folder. It's one file with every figure
in it, so you copy one file and open it in your browser, with no web server or internet needed.

## Copying the report to your laptop

Run these **on your laptop**, not on ursa. Write the ursa path out in full with your own name:
`$USER` on your laptop would be your laptop's user name.

**On the NOAA network or VPN**, straight from ursa's data transfer node:

```bash
scp First.Last@dtn-ursa.fairmont.rdhpcs.noaa.gov:/scratch3/NCEPDEV/da/First.Last/obsmon/myexpt/obsmon_report.html .
```

**From anywhere**, through your SSH tunnel. Log in to ursa as usual and note the
`Local port XXXXX forwarded` line, then in a second terminal on your laptop:

```bash
scp -P XXXXX First.Last@localhost:/scratch3/NCEPDEV/da/First.Last/obsmon/myexpt/obsmon_report.html .
```

**WinSCP:** connect to `dtn-ursa.fairmont.rdhpcs.noaa.gov` (or `localhost` with your port) and drag the
file over. On Windows, PowerShell also has `scp` built in.

## What's in it

- **Status table** at the top: each obs space's status, cycles found and any missing cycles.
- **Dropdowns** for obs space, variable, channel (radiances) and domain. The domain switches the maps
  too: NH and SH are polar views, CONUS a Lambert view.
- **Figures** in the order most people check an experiment: counts, O-F and O-A over time, maps over
  the window, then the newest cycle.
- Click a figure to enlarge it (arrow keys step through them). **Save** under a figure downloads the PNG.
- Each figure has the experiment name and cycle window in its corner, so it still says where it came
  from in a slide.

## Naming it

The name defaults to your experiment's folder name. To set it, add `--name`:

```bash
python -m obs_monitor.pipelines.experiment --config myexpt.yaml --name "Control"
```

or put it in the run YAML:

```yaml
report: {name: "Control"}
```

## Size

The figures are stored with 256 colors, which looks the same and takes about 40% of the space. A
longer window doesn't make it bigger. More obs spaces, variables, channels and map domains do.

If it gets too big to copy, `--linked` (or `report: {linked: true}`) writes a small page that links to
the PNGs instead of holding them. That page only works next to the PNGs, so it's for opening on ursa or
copying with the whole output folder.

## Rebuilding without rerunning

To write the report again for an output folder, e.g. with another name:

```bash
python -m obs_monitor.pipelines.report /scratch3/NCEPDEV/da/$USER/obsmon/myexpt --name "Control"
```

It takes seconds. Add `--original-pngs` to store the figures exactly as saved, without the colour
reduction.

To skip the report, add `--no-report` to the run (or `report: false` in the YAML).

## Other files in the output folder

```
obsmon_report.html     the report
*.png                  every figure, as separate files (ATMS figures in rad/atms/noaa-20/)
obsmon_status.json     ok, partial, no_data or failed for each obs space, with any missing cycles
summaries/             per-cycle statistics, so a rerun only reads new cycles
```

Use a separate output folder for each experiment. A run replaces the figures, status and report of
the last run in the same folder.
