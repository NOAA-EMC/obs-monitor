# obs-monitor
Observation Monitoring Tools and Pages

## Code Managers:
Ed Safford @EdwardSafford-NOAA
Cory Martin @CoryMartin-NOAA
Kevin Dougherty @KevinDougherty-NOAA

## Documentation:
[Wiki](https://github.com/NOAA-EMC/obs-monitor/wiki)

## Running obs-monitor on your own experiment
`obs-monitor-exp` turns your experiment's JEDI diag files into figures (observation counts, O-F and O-A
over time, maps) and puts them in one report file you open in your browser.

On ursa, with your experiment's diag tarballs under its COMROOT:
```bash
cd /path/to/obs-monitor
module use $PWD/modulefiles
module load obs-monitor/ursa
export PYTHONPATH=$PWD/src:$PYTHONPATH

python -m obs_monitor.pipelines.experiment --config myexpt.yaml
```
Then copy `obsmon_report.html` from the output folder to your laptop and double-click it.

**Start with the [Quick start](docs/quick-start.md)**, which shows what goes in `myexpt.yaml`. The
[user guide](docs/README.md) covers set-up, other ways to give it your data, choosing what gets plotted,
the report, and troubleshooting.
