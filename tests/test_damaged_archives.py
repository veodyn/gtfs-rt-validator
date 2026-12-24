from __future__ import annotations

import struct
import zipfile
import zlib
from dataclasses import replace
from pathlib import Path

import pytest
from gtfs_validator import open_feed_view

from gtfs_rt_validator.static.adapter import (
    SEVEN_TABLES,
    StaticLoadError,
    _check_every_table_arrived,
    load_static,
    load_static_as_onebusaway,
)
from gtfsfixtures import build_feed, corrupt_entry_payload, minimal_tables

BOTH_READERS = pytest.mark.parametrize("load", [load_static, load_static_as_onebusaway])

LOCAL_FLAGS, LOCAL_METHOD, LOCAL_CRC = 6, 8, 14
CENTRAL_FLAGS, CENTRAL_METHOD, CENTRAL_CRC = 8, 10, 16
CENTRAL_FIXED, CENTRAL_LENGTHS = 46, 28
ENCRYPTED = 1
UNKNOWN_METHOD = 99


def overwrite_headers(
    path: Path, filename: str, layout: str, local: int, central: int, value: int
) -> Path:
    raw = bytearray(path.read_bytes())
    with zipfile.ZipFile(path) as archive:
        record = archive.start_dir
        for info in archive.infolist():
            if info.filename == filename:
                break
            record += CENTRAL_FIXED + sum(struct.unpack_from("<HHH", raw, record + CENTRAL_LENGTHS))
        struct.pack_into(layout, raw, archive.getinfo(filename).header_offset + local, value)
    struct.pack_into(layout, raw, record + central, value)
    path.write_bytes(bytes(raw))
    return path


def set_method(path: Path, filename: str, method: int) -> Path:
    return overwrite_headers(path, filename, "<H", LOCAL_METHOD, CENTRAL_METHOD, method)


def truncate_entry_payload(path: Path, filename: str) -> Path:
    with zipfile.ZipFile(path) as archive:
        contents = {name: archive.read(name) for name in archive.namelist()}
    deflater = zlib.compressobj(wbits=-zlib.MAX_WBITS)
    whole = deflater.compress(contents[filename]) + deflater.flush()
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in contents.items():
            if name == filename:
                archive.writestr(name, whole[:-12], zipfile.ZIP_STORED)
            else:
                archive.writestr(name, content)
    return set_method(path, filename, zipfile.ZIP_DEFLATED)


@BOTH_READERS
@pytest.mark.parametrize("filename", ["stops.txt", "stop_times.txt", "shapes.txt"])
def test_a_truncated_table_is_a_load_failure(tmp_path, load, filename):
    path = truncate_entry_payload(build_feed(tmp_path, minimal_tables()), filename)

    with pytest.raises(StaticLoadError, match=filename):
        load(path)


@BOTH_READERS
def test_a_table_that_will_not_inflate_is_a_load_failure(tmp_path, load):
    path = corrupt_entry_payload(build_feed(tmp_path, minimal_tables()), "stop_times.txt")

    with pytest.raises(StaticLoadError, match=r"stop_times\.txt"):
        load(path)


@BOTH_READERS
def test_an_encrypted_table_is_a_load_failure(tmp_path, load):
    path = build_feed(tmp_path, minimal_tables())
    overwrite_headers(path, "stops.txt", "<H", LOCAL_FLAGS, CENTRAL_FLAGS, ENCRYPTED)

    with pytest.raises(StaticLoadError, match=r"stops\.txt"):
        load(path)


@BOTH_READERS
def test_an_unknown_compression_method_is_a_load_failure(tmp_path, load):
    path = set_method(build_feed(tmp_path, minimal_tables()), "stops.txt", UNKNOWN_METHOD)

    with pytest.raises(StaticLoadError, match=r"stops\.txt"):
        load(path)


def test_compat_reads_a_table_whose_only_damage_is_its_checksum_as_the_jar_does(tmp_path):
    path = build_feed(tmp_path, minimal_tables())
    overwrite_headers(path, "stops.txt", "<I", LOCAL_CRC, CENTRAL_CRC, 0)

    assert len(load_static_as_onebusaway(path).stops) == 2


def test_compat_does_not_open_a_damaged_shapes_file_it_was_told_to_ignore(tmp_path):
    path = truncate_entry_payload(build_feed(tmp_path, minimal_tables()), "shapes.txt")

    assert load_static_as_onebusaway(path, ignore_shapes=True).shapes == []


def test_a_requested_table_the_loader_did_not_return_is_a_load_failure(tmp_path):
    path = build_feed(tmp_path, minimal_tables())

    with open_feed_view(path, tables=list(SEVEN_TABLES)) as loaded:
        dropped = replace(loaded, tables=loaded.tables - {"stops.txt"})
        with pytest.raises(StaticLoadError) as caught:
            _check_every_table_arrived(dropped, SEVEN_TABLES)

    assert str(caught.value) == "stops.txt was requested but the loader did not return it"


@BOTH_READERS
def test_an_unzipped_feed_directory_loads(tmp_path, load):
    unzipped = tmp_path / "unzipped"
    with zipfile.ZipFile(build_feed(tmp_path, minimal_tables())) as archive:
        archive.extractall(unzipped)

    assert len(load(unzipped).stop_times) == 2
