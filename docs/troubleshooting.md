# Troubleshooting

[Docs home](README.md)

Find the message you see, then do what it says. The last lines of the log usually name the problem.

## Setting up

**`ModuleNotFoundError: No module named 'obs_monitor'`**
`PYTHONPATH` isn't set, or was set from another folder. From your copy of obs-monitor, run
`export PYTHONPATH=$PWD/src:$PYTHONPATH`.

**`No module named 'cartopy'` (or `netCDF4`, `yaml`, `matplotlib`)**
The module isn't loaded, or a conda environment is active and its Python is used instead. Run
`conda deactivate` until no environment shows in your prompt, then load the module again
([Set up on ursa](setup-ursa.md#2-load-it-every-new-shell)).

<a id="emcpy"></a>
**`obs-monitor needs EMCPy at the commit in requirements.txt`**, or the warning
**`EMCPy is at commit ..., obs-monitor is tested with ...`**
The shared environment the ursa module loads has an older EMCPy than obs-monitor needs. You can't fix
this yourself. Tell the obs-monitor code managers (listed in the main README), who maintain it.

## Finding your files

**`No tarball for 2026100100: /.../gdas.t00z.atmos_analysis.ioda_hofx.tar.gz`**, for every cycle
obs-monitor didn't find the tarballs where it expected. Check that:
- `comroot` is the folder that holds your `gdas.YYYYMMDD` folders: `ls <comroot>` should list them.
- The tarball named in the message exists. If that cycle only has an `..._ioda_hofx_stats.tar.gz`, your
  experiment saved statistics, not diag files, and obs-monitor can't use those
  ([which files it needs](your-data.md)).
- For a `gfs` run, `run: gfs` is set under `source`.

For only some cycles, it means those cycles are missing. The run carries on and they show as gaps.

**`No files for any configured obs space matched <path> between ... and ...`**
Nothing matched `--input` and `--pattern` (or the `glob` template) in your cycle window. Compare the path
in the message with one of your real files, character by character, and check the dates. See
[Files with other names](your-data.md#files-with-other-names-or-in-folders-by-date).

**`Found files for obs spaces with no configuration, skipped: ...`**
Those files are there but obs-monitor has no settings for them. To plot them,
[add them](what-gets-plotted.md#adding-an-obs-space).

**An obs space shows `no_data`**
No files for it in the window. If it's one you don't run, leave it out of `obs_spaces:`.

## Run YAML and options

**`invalid YAML: while parsing a flow mapping ... expected ',' or '}', but got '{'`**
A path with `{obs_space}` or `{cycle:...}` is inside a one-line `{ }` mapping. Write that part over
several lines, as in [the glob example](your-data.md#files-with-other-names-or-in-folders-by-date).

**`unknown obs space(s) [...]. Known: [...]`**
A typo, or an obs space without settings. The message lists every name it knows.

**`unknown key(s) [...]. Allowed: [...]`**
A typo in the run YAML or an obs-space file. The message lists the keys it accepts.

**`... must be an absolute path`**
Write paths in full from `/`. `$USER` and `~` are fine.

**`--config cannot be combined with other options; put them in the YAML.`**
With `--config`, only `--name`, `--linked` and `--no-report` can be added. Put cycles, obs spaces and
paths in the YAML ([Reference](reference.md#run-yaml)).

**`Obs space '...' is defined in both .../conventional.yaml and .../my_obs_spaces.yaml.`**
Your file redefines an obs space obs-monitor already ships. Remove it from your file and edit the
shipped entry instead ([Variables](what-gets-plotted.md#variables)).

## Reading and plotting

**`No figures were produced.`**
Files were found but none could be read. Look higher in the log for `could not read/reduce` lines,
which name each file and the reason. The usual cause is files that aren't diag files, e.g. the
`*_output_atmos.nc` statistics files ([which files it needs](your-data.md)).

**An obs space shows `partial` or `failed`**
`partial`: some cycles were missing, listed in the log and in the report's status table. `failed`: an
error, printed in full in the log, and the other obs spaces still run.

## Copying the report

**`scp: ... No such file or directory`**
Check the path on ursa with `ls`. If you wrote `$USER` in the scp command, write your name instead:
on your laptop `$USER` is your laptop's user name.

## Still stuck

Reach out to the code managers (listed in the main README) the command you ran and the last 30 lines of the log.
