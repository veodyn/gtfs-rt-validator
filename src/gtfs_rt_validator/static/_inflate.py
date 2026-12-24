from __future__ import annotations

import struct
import zipfile
import zlib
from pathlib import Path

_LOCAL_HEADER_BYTES = 30
_NAME_AND_EXTRA_LENGTHS = 26
_CHUNK_BYTES = 1 << 16


def inflate_failure(path: Path, filename: str) -> str | None:
    if path.is_dir():
        return None
    with zipfile.ZipFile(path) as archive:
        entry = archive.NameToInfo.get(filename)
    if entry is None or entry.compress_type != zipfile.ZIP_DEFLATED:
        return None
    inflater = zlib.decompressobj(wbits=-zlib.MAX_WBITS)
    with path.open("rb") as raw:
        raw.seek(entry.header_offset)
        header = raw.read(_LOCAL_HEADER_BYTES)
        raw.seek(sum(struct.unpack_from("<HH", header, _NAME_AND_EXTRA_LENGTHS)), 1)
        remaining = entry.compress_size
        try:
            while remaining > 0 and not inflater.eof:
                chunk = raw.read(min(_CHUNK_BYTES, remaining))
                if not chunk:
                    break
                remaining -= len(chunk)
                inflater.decompress(chunk)
        except zlib.error as failure:
            return str(failure)
    return None if inflater.eof else "the compressed data ends early"
