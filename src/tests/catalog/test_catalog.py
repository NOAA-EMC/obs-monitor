"""
Tests for obs_monitor.io.catalog against synthetic COM trees.

Tarball contents are small dummy files: the catalog never opens diag files,
it only finds and extracts them (reading is tested in tests/ioda).
"""

from __future__ import annotations

import io
import os
import tarfile
from datetime import datetime
from pathlib import Path

import pytest

from obs_monitor.io.catalog import (
    CatalogError,
    ComTarballLocator,
    GlobLocator,
    build_inventory,
)
from obs_monitor.io.timewindow import cycle_range

ATMOS = ["prepbufr_adpsfc", "prepbufr_adpupa", "prepbufr_sfcshp", "radiance_atms_n20"]


def _payload(obs_space: str, cycle: datetime) -> bytes:
    return f"{obs_space} {cycle:%Y%m%d%H}\n".encode() * 100


def make_com_tarball(comroot: Path, cycle: datetime, obs_spaces=ATMOS, component="atmos", run="gdas",
                     extra_members: dict[str, bytes] | None = None) -> Path:
    """Write {comroot}/{run}.YYYYMMDD/HH/analysis/{component}/{run}.tHHz.{component}_analysis.ioda_hofx.tar.gz"""
    d = comroot / f"{run}.{cycle:%Y%m%d}" / f"{cycle:%H}" / "analysis" / component
    d.mkdir(parents=True, exist_ok=True)
    tar_path = d / f"{run}.t{cycle:%H}z.{component}_analysis.ioda_hofx.tar.gz"
    members = {f"diag_{s}_{cycle:%Y%m%d%H}.nc": _payload(s, cycle) for s in obs_spaces}
    members.update(extra_members or {})
    with tarfile.open(tar_path, "w:gz") as tar:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return tar_path


CYCLES = cycle_range("2026093000", "2026093018", 6)


@pytest.fixture
def com(tmp_path):
    comroot = tmp_path / "COMROOT" / "prjedi"
    for c in CYCLES:
        if c == CYCLES[1]:
            continue                                     # 06Z tarball missing entirely
        spaces = ATMOS if c != CYCLES[2] else ATMOS[:2]  # 12Z missing sfcshp and atms
        make_com_tarball(comroot, c, spaces)
    return comroot


# ---------------------------------------------------------------------------
# ComTarballLocator
# ---------------------------------------------------------------------------

class TestComTarballLocator:

    def test_tarball_path_matches_gw_layout(self, tmp_path):
        loc = ComTarballLocator(tmp_path / "c", tmp_path / "w", component="atmos")
        assert loc.tarball(datetime(2026, 9, 30, 18)) == (
            tmp_path / "c/gdas.20260930/18/analysis/atmos/gdas.t18z.atmos_analysis.ioda_hofx.tar.gz")

    def test_extracts_only_requested(self, com, tmp_path):
        work = tmp_path / "work"
        loc = ComTarballLocator(com, work, component="atmos")
        found = loc.locate(CYCLES[0], ["prepbufr_adpsfc", "radiance_atms_n20"])
        assert set(found) == {"prepbufr_adpsfc", "radiance_atms_n20"}
        assert found["prepbufr_adpsfc"] == work / "2026093000" / "diag_prepbufr_adpsfc_2026093000.nc"
        assert found["prepbufr_adpsfc"].read_bytes() == _payload("prepbufr_adpsfc", CYCLES[0])
        assert sorted(p.name for p in (work / "2026093000").iterdir()) == [
            "diag_prepbufr_adpsfc_2026093000.nc", "diag_radiance_atms_n20_2026093000.nc"]

    def test_all_available_when_none_requested(self, com, tmp_path):
        loc = ComTarballLocator(com, tmp_path / "work", component="atmos")
        assert set(loc.locate(CYCLES[0])) == set(ATMOS)
        assert set(loc.locate(CYCLES[2])) == set(ATMOS[:2])

    def test_missing_tarball_and_member(self, com, tmp_path):
        loc = ComTarballLocator(com, tmp_path / "work", component="atmos")
        assert loc.locate(CYCLES[1], ATMOS) == {}
        assert set(loc.locate(CYCLES[2], ATMOS)) == {"prepbufr_adpsfc", "prepbufr_adpupa"}

    def test_reuses_extracted_file(self, com, tmp_path):
        loc = ComTarballLocator(com, tmp_path / "work", component="atmos")
        p = loc.locate(CYCLES[0], ["prepbufr_adpsfc"])["prepbufr_adpsfc"]
        mtime = p.stat().st_mtime_ns
        assert loc.locate(CYCLES[0], ["prepbufr_adpsfc"])["prepbufr_adpsfc"].stat().st_mtime_ns == mtime

    def test_re_extracts_truncated_file(self, com, tmp_path):
        loc = ComTarballLocator(com, tmp_path / "work", component="atmos")
        p = loc.locate(CYCLES[0], ["prepbufr_adpsfc"])["prepbufr_adpsfc"]
        p.write_bytes(b"partial")
        loc.locate(CYCLES[0], ["prepbufr_adpsfc"])
        assert p.read_bytes() == _payload("prepbufr_adpsfc", CYCLES[0])

    def test_unsafe_members_never_written_outside_work_dir(self, tmp_path):
        comroot, work = tmp_path / "c", tmp_path / "w"
        c = CYCLES[0]
        evil = f"../../diag_prepbufr_adpsfc_{c:%Y%m%d%H}.nc"
        make_com_tarball(comroot, c, obs_spaces=[], extra_members={evil: b"evil"})
        found = ComTarballLocator(comroot, work, component="atmos").locate(c, ["prepbufr_adpsfc"])
        assert found == {}
        assert not (tmp_path / f"diag_prepbufr_adpsfc_{c:%Y%m%d%H}.nc").exists()

    def test_member_in_subdirectory_is_found(self, tmp_path):
        comroot, work = tmp_path / "c", tmp_path / "w"
        c = CYCLES[0]
        name = f"diag_prepbufr_adpsfc_{c:%Y%m%d%H}.nc"
        make_com_tarball(comroot, c, obs_spaces=[], extra_members={f"./diags/{name}": b"x"})
        found = ComTarballLocator(comroot, work, component="atmos").locate(c, ["prepbufr_adpsfc"])
        assert found["prepbufr_adpsfc"] == work / "2026093000" / name

    def test_corrupt_tarball_is_treated_as_missing(self, tmp_path, caplog):
        comroot, work = tmp_path / "c", tmp_path / "w"
        tar_path = make_com_tarball(comroot, CYCLES[0])
        tar_path.write_bytes(b"not a tarball")
        assert ComTarballLocator(comroot, work, component="atmos").locate(CYCLES[0], ATMOS) == {}
        assert "Could not read" in caplog.text

    def test_relative_paths_rejected(self, tmp_path):
        with pytest.raises(CatalogError, match="absolute"):
            ComTarballLocator("relative/com", tmp_path, component="atmos")
        with pytest.raises(CatalogError, match="absolute"):
            ComTarballLocator(tmp_path, "relative/work", component="atmos")

    def test_bad_member_template(self, tmp_path):
        with pytest.raises(CatalogError, match="must not contain '/'"):
            ComTarballLocator(tmp_path, tmp_path, component="atmos", member_template="x/{obs_space}_{cycle:%H}.nc")
        with pytest.raises(CatalogError, match="obs_space"):
            ComTarballLocator(tmp_path, tmp_path, component="atmos", member_template="diag_{cycle:%H}.nc")


# ---------------------------------------------------------------------------
# GlobLocator
# ---------------------------------------------------------------------------

class TestGlobLocator:

    @pytest.fixture
    def expt(self, tmp_path):
        root = tmp_path / "expt"
        for c in CYCLES[:2]:
            d = root / f"{c:%Y%m%d%H}"
            d.mkdir(parents=True)
            for s in ATMOS[:3]:
                (d / f"diag_{s}_{c:%Y%m%d%H}.nc").write_bytes(b"x")
        (root / f"{CYCLES[0]:%Y%m%d%H}" / "notes.txt").write_text("not a diag")
        return root

    def test_locate_named(self, expt):
        loc = GlobLocator(str(expt) + "/{cycle:%Y%m%d%H}/diag_{obs_space}_{cycle:%Y%m%d%H}.nc")
        found = loc.locate(CYCLES[0], ["prepbufr_adpsfc", "radiance_atms_n20"])
        assert set(found) == {"prepbufr_adpsfc"}
        assert found["prepbufr_adpsfc"] == expt / "2026093000" / "diag_prepbufr_adpsfc_2026093000.nc"

    def test_locate_all(self, expt):
        loc = GlobLocator(str(expt) + "/{cycle:%Y%m%d%H}/diag_{obs_space}_{cycle:%Y%m%d%H}.nc")
        assert set(loc.locate(CYCLES[0])) == set(ATMOS[:3])
        assert loc.locate(CYCLES[3]) == {}

    def test_template_validation(self, tmp_path):
        with pytest.raises(CatalogError, match="obs_space"):
            GlobLocator(str(tmp_path) + "/diag_{cycle:%Y%m%d%H}.nc")
        with pytest.raises(CatalogError, match="absolute"):
            GlobLocator("expt/diag_{obs_space}_{cycle:%Y%m%d%H}.nc")

    @pytest.mark.parametrize("name", [
        "diag_{obs_space}_{cycle:%Y%m%d%H}_{member}.nc",     # unknown field
        "diag_{obs_space}_{cycle:%Y%m%d%H}}.nc",             # unbalanced brace
        "diag_{obs_space}_{cycle:%Y%m%d%H}_{0}.nc",          # positional field
        "diag_{obs_space}_{cycle.nope}_{cycle:%Y}.nc",       # bad attribute
    ])
    def test_template_must_format(self, tmp_path, name):
        with pytest.raises(CatalogError, match="not valid"):
            GlobLocator(str(tmp_path / name))


class TestExtractionTimes:

    def _tar(self, comroot: Path, cycle: datetime, data: bytes, mtime: float) -> None:
        d = comroot / f"gdas.{cycle:%Y%m%d}" / f"{cycle:%H}" / "analysis" / "atmos"
        d.mkdir(parents=True, exist_ok=True)
        tb = d / f"gdas.t{cycle:%H}z.atmos_analysis.ioda_hofx.tar.gz"
        with tarfile.open(tb, "w:gz", format=tarfile.PAX_FORMAT) as tar:       # PAX keeps fractional mtimes
            info = tarfile.TarInfo(f"diag_prepbufr_adpsfc_{cycle:%Y%m%d%H}.nc")
            info.size, info.mtime = len(data), mtime
            tar.addfile(info, io.BytesIO(data))

    def test_extracted_file_keeps_member_time_and_is_reused(self, tmp_path):
        self._tar(tmp_path / "com", CYCLES[0], b"a" * 100, mtime=1_700_000_000)
        loc = ComTarballLocator(tmp_path / "com", tmp_path / "work", "atmos")
        path = loc.locate(CYCLES[0], ["prepbufr_adpsfc"])["prepbufr_adpsfc"]
        assert int(path.stat().st_mtime) == 1_700_000_000
        loc2 = ComTarballLocator(tmp_path / "com", tmp_path / "work", "atmos")
        loc2.locate(CYCLES[0], ["prepbufr_adpsfc"])
        assert not loc2.extracted                                         # reused, not written again

    def test_remade_tarball_same_size_is_re_extracted(self, tmp_path):
        self._tar(tmp_path / "com", CYCLES[0], b"a" * 100, mtime=1_700_000_000)
        loc = ComTarballLocator(tmp_path / "com", tmp_path / "work", "atmos")
        path = loc.locate(CYCLES[0], ["prepbufr_adpsfc"])["prepbufr_adpsfc"]
        self._tar(tmp_path / "com", CYCLES[0], b"b" * 100, mtime=1_700_003_600)   # analysis re-run
        loc2 = ComTarballLocator(tmp_path / "com", tmp_path / "work", "atmos")
        loc2.locate(CYCLES[0], ["prepbufr_adpsfc"])
        assert path.read_bytes() == b"b" * 100 and int(path.stat().st_mtime) == 1_700_003_600

    def locate(self, tmp_path):
        loc = ComTarballLocator(tmp_path / "com", tmp_path / "work", "atmos")
        return loc, loc.locate(CYCLES[0], ["prepbufr_adpsfc"])["prepbufr_adpsfc"]

    def test_fractional_member_time_kept_exactly(self, tmp_path):
        self._tar(tmp_path / "com", CYCLES[0], b"a" * 100, mtime=1_700_000_000.1)
        _, path = self.locate(tmp_path)
        assert path.stat().st_mtime_ns == 1_700_000_000_100_000_000             # not ...099999904 from a float
        loc2, _ = self.locate(tmp_path)
        assert not loc2.extracted

    def test_replacement_within_the_same_second_is_re_extracted(self, tmp_path):
        """Same size, same whole second, different fraction: a different file."""
        self._tar(tmp_path / "com", CYCLES[0], b"a" * 100, mtime=1_700_000_000.25)
        _, path = self.locate(tmp_path)
        self._tar(tmp_path / "com", CYCLES[0], b"b" * 100, mtime=1_700_000_000.75)
        loc2, path = self.locate(tmp_path)
        assert loc2.extracted and path.read_bytes() == b"b" * 100
        assert path.stat().st_mtime_ns == 1_700_000_000_750_000_000

    def test_whole_second_filesystem_still_reuses(self, tmp_path):
        """Filesystems that keep only whole seconds drop the fraction: same second still counts as the same file."""
        self._tar(tmp_path / "com", CYCLES[0], b"a" * 100, mtime=1_700_000_000.6)
        _, path = self.locate(tmp_path)
        os.utime(path, ns=(1_700_000_000_000_000_000,) * 2)                     # what such a filesystem keeps
        loc2, _ = self.locate(tmp_path)
        assert not loc2.extracted
        os.utime(path, ns=(1_699_999_999_000_000_000,) * 2)                     # a different second is not
        loc3, _ = self.locate(tmp_path)
        assert loc3.extracted


class TestCleanup:

    def test_removes_only_what_it_extracted(self, com, tmp_path):
        loc = ComTarballLocator(com, tmp_path / "work", "atmos")
        out = loc.extract_dir(CYCLES[0])
        out.mkdir(parents=True)
        mine = out / "mine.txt"
        mine.write_text("user file in the same folder")
        found = loc.locate(CYCLES[0], ["prepbufr_adpsfc", "prepbufr_adpupa"])
        assert loc.cleanup() == 2
        assert not any(p.exists() for p in found.values())
        assert mine.is_file() and out.is_dir()                  # folder not empty, so kept

    def test_reused_files_are_not_removed(self, com, tmp_path):
        loc = ComTarballLocator(com, tmp_path / "work", "atmos")
        path = loc.locate(CYCLES[0], ["prepbufr_adpsfc"])["prepbufr_adpsfc"]
        loc2 = ComTarballLocator(com, tmp_path / "work", "atmos")   # a later run finds it already extracted
        assert loc2.locate(CYCLES[0], ["prepbufr_adpsfc"]) == {"prepbufr_adpsfc": path}
        assert loc2.cleanup() == 0 and path.is_file()

    def test_empty_folders_removed_up_to_work_dir(self, com, tmp_path):
        loc = ComTarballLocator(com, tmp_path / "work", "atmos")
        loc.locate(CYCLES[0], ["prepbufr_adpsfc"])
        loc.cleanup()
        assert not loc.extract_dir(CYCLES[0]).exists() and (tmp_path / "work").is_dir()

    def test_never_removes_outside_work_dir(self, com, tmp_path):
        loc = ComTarballLocator(com, tmp_path / "work", "atmos")
        outside = tmp_path / "precious.nc"
        outside.write_text("x")
        loc.extracted.add(outside)                              # should be impossible; check the guard anyway
        link = tmp_path / "work" / "link.nc"
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(outside)
        loc.extracted.add(link)
        assert loc.cleanup() == 0
        assert outside.is_file() and link.is_symlink()


# ---------------------------------------------------------------------------
# Inventory
# ---------------------------------------------------------------------------

class TestInventory:

    def test_coverage_and_missing(self, com, tmp_path):
        loc = ComTarballLocator(com, tmp_path / "work", component="atmos")
        inv = build_inventory(loc, CYCLES, ATMOS)
        assert inv.found_cycles("prepbufr_adpsfc") == [CYCLES[0], CYCLES[2], CYCLES[3]]
        assert inv.missing_cycles("prepbufr_adpsfc") == [CYCLES[1]]
        assert inv.missing_cycles("radiance_atms_n20") == [CYCLES[1], CYCLES[2]]
        assert inv.coverage("prepbufr_adpsfc") == pytest.approx(0.75)
        assert inv.path("prepbufr_adpupa", CYCLES[1]) is None
        row = {r["obs_space"]: r for r in inv.summary()}["prepbufr_sfcshp"]
        assert row == {"obs_space": "prepbufr_sfcshp", "found": 2, "expected": 4,
                       "missing": ["2026093006", "2026093012"]}

    def test_tarball_read_once_per_cycle(self, com, tmp_path, monkeypatch):
        loc = ComTarballLocator(com, tmp_path / "work", component="atmos")
        calls = []
        real_open = tarfile.open
        monkeypatch.setattr(tarfile, "open", lambda *a, **k: calls.append(a[0]) or real_open(*a, **k))
        build_inventory({s: loc for s in ATMOS}, CYCLES, ATMOS)
        assert len(calls) == 3                       # 3 tarballs exist; each opened once for all 4 obs spaces

    def test_missing_locator_raises(self, com, tmp_path):
        loc = ComTarballLocator(com, tmp_path / "work", component="atmos")
        with pytest.raises(CatalogError, match="No locator"):
            build_inventory({"prepbufr_adpsfc": loc}, CYCLES, ["prepbufr_adpsfc", "radiance_atms_n20"])


def test_extract_dir_template(tmp_path):
    import tarfile as _t
    cycle = datetime(2026, 10, 1, 0)
    com = tmp_path / "com/gdas.20261001/00/analysis/atmos"
    com.mkdir(parents=True)
    f = com / "diag_prepbufr_adpsfc_2026100100.nc"
    f.write_bytes(b"x" * 10)
    with _t.open(com / "gdas.t00z.atmos_analysis.ioda_hofx.tar.gz", "w:gz") as tar:
        tar.add(f, arcname=f.name)
    f.unlink()
    loc = ComTarballLocator(tmp_path / "com", tmp_path / "tgt", component="atmos",
                            extract_dir_template="{work_dir}/{run}.{cycle:%Y%m%d}/{cycle:%H}/{component}")
    found = loc.locate(cycle, ["prepbufr_adpsfc"])
    assert found["prepbufr_adpsfc"] == tmp_path / "tgt/gdas.20261001/00/atmos/diag_prepbufr_adpsfc_2026100100.nc"
