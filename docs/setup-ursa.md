# Set up on ursa

[Docs home](README.md)

You need a copy of obs-monitor (once), then three lines in every new shell.

## 1. Get obs-monitor (once)

```bash
cd /scratch3/NCEPDEV/da/$USER          # or wherever you keep code
git clone https://github.com/NOAA-EMC/obs-monitor.git
```

To update it later: `cd obs-monitor && git pull`.

## 2. Load it (every new shell)

```bash
cd /scratch3/NCEPDEV/da/$USER/obs-monitor
module use $PWD/modulefiles
module load obs-monitor/ursa
export PYTHONPATH=$PWD/src:$PYTHONPATH
```

If you have a conda environment active, run `conda deactivate` first, 
until no environment is shown. Its Python would be used instead of the
module's, and obs-monitor would fail with missing or wrong packages.

To skip typing this each time, put the four lines in a file, e.g. `~/obsmon_env.sh`, and run
`source ~/obsmon_env.sh` in each new shell.

## 3. Check it works

```bash
python -c "import obs_monitor.plotting.figures" && echo ready
```

You should see `ready` and nothing else. If you see a message about EMCPy instead, see
[Troubleshooting](troubleshooting.md#emcpy).

Next: [Quick start](quick-start.md).
