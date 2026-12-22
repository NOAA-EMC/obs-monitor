"""
obs_monitor.plotting.map_views
==============================

How to draw a map for one domain of ``regions.yaml``: projection, extent and
figure shape. The map shows the same box the domain's statistics use, so
"NH" on a map means exactly what it means in the NH time series.

=================================  ==========================================
Domain                             View
=================================  ==========================================
Global (the whole globe)           Plate Carrée, as before (file name unchanged)
A hemisphere (every longitude,     Polar stereographic centred on the pole,
reaching a pole), e.g. NH, SH      with a round edge at the domain's other
                                   latitude (the equator for NH and SH)
A box away from the equator,       Lambert conformal centred on the box,
e.g. CONUS, Europe                 a little larger than the box
A box near the equator,            Plate Carrée zoomed to the box
e.g. Africa
=================================  ==========================================

The gridded window maps are the same 2.5° boxes in every view: a regional map
zooms in, it doesn't add detail.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

#: A box whose centre is at least this far from the equator gets Lambert conformal.
LAMBERT_MIN_LAT = 20.0
#: Views without tick labels under the map: colorbar closer and no wider than the map.
_TIGHT = (("pad", 0.04), ("shrink", 0.8))


@dataclass(frozen=True)
class MapView:
    """Everything a map figure needs to draw one domain (see module docstring)."""
    name: str                      # domain name, e.g. "NH"
    projection: str                # EMCPy projection: plcarr, npstere, spstere, lambert
    domain: Any                    # EMCPy domain: "global", or ("custom", {...})
    figsize: tuple[float, float]
    round_edge: bool = False       # polar views: clip to a circle at the domain's edge latitude
    axis_labels: bool = True       # "Longitude"/"Latitude" only mean something on Plate Carrée
    colorbar: tuple = ()           # extra matplotlib colorbar options, e.g. (("shrink", 0.8),)

    @property
    def is_global(self) -> bool:
        return self.domain == "global"


def _ticks(lo: float, hi: float, n: int = 5) -> tuple[float, ...]:
    """About ``n`` round tick values between ``lo`` and ``hi``."""
    span = hi - lo
    step = next(s for s in (1, 2, 5, 10, 15, 20, 30, 45, 60, 90) if span / s <= n)
    first = -(-lo // step) * step
    out, v = [], first
    while v <= hi + 1e-9:
        out.append(float(v))
        v += step
    return tuple(out)


def map_view(name: str, lat_min: float = -90, lat_max: float = 90, lon_min: float = -180,
             lon_max: float = 180) -> MapView:
    """The view for a domain box (``lon_min > lon_max`` wraps across the dateline)."""
    lon_span = (lon_max - lon_min) % 360 or 360
    if lon_span >= 360 and lat_min <= -90 and lat_max >= 90:
        return MapView(name, "plcarr", "global", (12, 6))
    if lon_span >= 360 and lat_max >= 90:
        return MapView(name, "npstere", ("custom", {"extent": (-180, 180, lat_min, 90), "xticks": (), "yticks": ()}),
                       (8, 8), round_edge=True, axis_labels=False, colorbar=_TIGHT)
    if lon_span >= 360 and lat_min <= -90:
        return MapView(name, "spstere", ("custom", {"extent": (-180, 180, -90, lat_max), "xticks": (), "yticks": ()}),
                       (8, 8), round_edge=True, axis_labels=False, colorbar=_TIGHT)

    pad_lon = max(2.0, 0.08 * lon_span)
    pad_lat = max(2.0, 0.08 * (lat_max - lat_min))
    west = lon_min - pad_lon
    east = lon_min + lon_span + pad_lon
    south, north = max(-90.0, lat_min - pad_lat), min(90.0, lat_max + pad_lat)
    cenlon = ((lon_min + lon_span / 2 + 180) % 360) - 180
    cenlat = (lat_min + lat_max) / 2
    aspect = (east - west) / max(north - south, 1)
    if abs(cenlat) >= LAMBERT_MIN_LAT:
        dd = {"extent": (west, east, south, north), "xticks": (), "yticks": (), "cenlon": cenlon, "cenlat": cenlat}
        return MapView(name, "lambert", ("custom", dd), (11, 7), axis_labels=False, colorbar=_TIGHT)
    dd = {"extent": (west, east, south, north), "xticks": _ticks(west, east), "yticks": _ticks(south, north),
          "cenlon": 0, "cenlat": 0}
    return MapView(name, "plcarr", ("custom", dd), (11, min(9, max(5, 11 / aspect + 1.5))))


def view_for(domain) -> MapView:
    """The view for a :class:`~obs_monitor.stats.regions.Domain`."""
    return map_view(domain.name, domain.lat_min, domain.lat_max, domain.lon_min, domain.lon_max)
