# Choosing what gets plotted

[Docs home](README.md)

What gets plotted is set at three levels: which **obs spaces**, which **variables** (or channels) in
each, and which **figures** for each.

## Obs spaces

An obs space's name is the part of the diag file name between `diag_` and the date:
`diag_prepbufr_adpsfc_2026100100.nc` is `prepbufr_adpsfc`. To list the obs spaces in one of your
tarballs:

```bash
tar -tzf gdas.t00z.atmos_analysis.ioda_hofx.tar.gz | sed -E 's/^diag_(.*)_[0-9]{10}\.nc$/\1/' | sort -u
```

obs-monitor comes with settings for these:

| Type | Obs spaces |
|---|---|
| Conventional | `prepbufr_adpsfc`, `prepbufr_adpupa`, `prepbufr_sfcshp` |
| Radiance | `radiance_atms_n20` |
| Aerosol | `aod_viirs_npp`, `aod_viirs_n20`, `aod_viirs_n21` |
| Snow | `snocvr_snomad`, `sfcsno`, `ims_snow` |

Choose which to run with `obs_spaces:` in the run YAML (a list, or `all`), or `--obs-space` on the
command line. For an obs space not in this table, [add your own](#adding-an-obs-space).

## Variables

The shipped settings only plot `stationPressure` for the conventional obs spaces. To list the variables
in one of your files:

```bash
python -c "import netCDF4, sys; print(*netCDF4.Dataset(sys.argv[1])['ombg'].variables)" diag_prepbufr_adpupa_2026100100.nc
```

To change the variables for a shipped obs space, edit its entry in your copy of obs-monitor, in
`src/obs_monitor/config/yaml/obs_spaces/` (`conventional.yaml` for the `prepbufr_` ones):

```yaml
  prepbufr_adpupa:
    component: atmos
    variables: [airTemperature, windEastward, windNorthward, specificHumidity]
```

Leave out `variables:` to plot every variable in the file. If `git pull` later refuses to update because
of your edit, run `git stash`, `git pull`, `git stash pop` to keep it.

## Channels

Radiance figures are made once per channel. `channels:` limits which:

```yaml
  radiance_atms_n20:
    ...
    channels: [1, 2, 3, 4, 5, 6, 7]
```

Leave it out for every channel.

## Adding an obs space

Put new obs spaces in a YAML file of your own, outside your copy of obs-monitor, e.g.
`/scratch3/NCEPDEV/da/$USER/my_obs_spaces.yaml`:

```yaml
obs_spaces:
  prepbufr_aircar:                     # the name from the diag file name
    component: atmos                   # tarball folder: analysis/atmos/
    variables: [airTemperature, windEastward, windNorthward]
```

Then add it to your run YAML, and add the new obs space to `obs_spaces:`:

```yaml
obs_space_config: /scratch3/NCEPDEV/da/$USER/my_obs_spaces.yaml
```

On the command line, the same is `--obs-space-config /scratch3/NCEPDEV/da/$USER/my_obs_spaces.yaml`.

A name can only be defined once. To change an obs space that obs-monitor already ships, edit the
shipped entry as in [Variables](#variables) instead of adding it to your file.

A new radiance gets the default figures for each channel. For the sensor-page figures too (all channels
on one figure), copy the `_radiance_figures` list from `radiance.yaml` to the top of your file and add
`figures: *radiance_figures` to the entry.

Every key an entry can have is listed at the top of each file in `src/obs_monitor/config/yaml/obs_spaces/`.

## Figures

Every obs space gets the default figure list in `src/obs_monitor/config/yaml/figures.yaml`:

- O-F and O-A mean over time, for Global, NH, SH and CONUS
- O-F and O-A mean maps over the window, for Global, NH, SH and CONUS
- observation counts over time, by QC class
- newest cycle: where the obs are, and each observation's O-F and O-A

To change it for one obs space, give that entry a `figures:` list. It replaces the defaults:

```yaml
  prepbufr_adpupa:
    component: atmos
    variables: [airTemperature]
    figures:
      - {type: time_series, field: ombg, stat: rms, qc: assimilated, domains: [Global, NH, SH]}
      - {type: map_gridded, field: ombg, stat: mean, qc: assimilated, domains: [Global, CONUS]}
      - {type: count_series, field: ombg}
```

Each figure type and its options are described at the top of `figures.yaml`. The domains (`Global`,
`NH`, `SH`, `CONUS`, `Europe`, `Africa`, `Asia`) are defined in
`src/obs_monitor/config/yaml/regions.yaml`.
