#!/usr/bin/env python3
"""Godot 4.2.2 PCK v2 reader, append-only repacker, and KPDIF001 delta builder/verifier."""
from __future__ import annotations

import hashlib
import pathlib
import struct
from typing import Any


def pad4(n: int) -> int:
    return (n + 3) & ~3


def pad16(n: int) -> int:
    return (n + 15) & ~15


def read_pck_index(pck_path: pathlib.Path) -> dict[str, Any]:
    with pck_path.open("rb") as f:
        magic = f.read(4)
        if magic != b"GDPC":
            raise ValueError(f"Not a Godot PCK: {magic!r}")
        fmt_ver, maj, min_, patch = struct.unpack("<4I", f.read(16))
        flags, file_base = struct.unpack("<IQ", f.read(12)) if fmt_ver >= 2 else (0, 0)
        reserved = f.read(64)
        (file_count,) = struct.unpack("<I", f.read(4))
        files = []
        for _ in range(file_count):
            (plen,) = struct.unpack("<I", f.read(4))
            raw_p = f.read(plen)
            p_str = raw_p.rstrip(b"\x00").decode("utf-8")
            ofs, sz = struct.unpack("<QQ", f.read(16))
            md5_hex = f.read(16).hex()
            fflags = struct.unpack("<I", f.read(4))[0] if fmt_ver >= 2 else 0
            files.append({
                "path": p_str,
                "offset": ofs,
                "size": sz,
                "md5": md5_hex,
                "flags": fflags,
            })
    return {
        "format_version": fmt_ver,
        "godot_version": (maj, min_, patch),
        "flags": flags,
        "file_base": file_base,
        "reserved": reserved,
        "files": files,
    }


def extract_pck_bytes(pck_path: pathlib.Path, file_base: int, entry: dict[str, Any]) -> bytes:
    with pck_path.open("rb") as f:
        f.seek(file_base + entry["offset"])
        return f.read(entry["size"])


def _serialize_entry(path_str: str, offset: int, size: int, md5_hex: str, flags: int) -> bytes:
    pb = path_str.encode("utf-8")
    plen = pad4(len(pb))
    pb_pad = pb + b"\x00" * (plen - len(pb))
    return (
        struct.pack("<I", plen)
        + pb_pad
        + struct.pack("<QQ", offset, size)
        + bytes.fromhex(md5_hex)
        + struct.pack("<I", flags)
    )


def build_pck_and_delta(
    orig_pck: pathlib.Path,
    replacements: dict[str, bytes],
    additions: dict[str, bytes],
    out_kpd: pathlib.Path,
    out_pck: pathlib.Path | None = None,
) -> dict[str, Any]:
    """Build an append-only PCK and minimal 3-command KPDIF001 delta.

    Unchanged file data bytes from `orig_pck` are copied via a single COPY command
    without duplicating any original game data into the delta payload.
    """
    idx = read_pck_index(orig_pck)
    orig_size = orig_pck.stat().st_size
    orig_file_base = idx["file_base"]
    orig_data_len = orig_size - orig_file_base

    existing_paths = {e["path"] for e in idx["files"]}
    for p in replacements:
        if p not in existing_paths:
            raise KeyError(f"Replacement path not in original PCK: {p}")
    for p in additions:
        if p in existing_paths:
            raise KeyError(f"Addition path already exists in original PCK: {p}")

    entries = [dict(e) for e in idx["files"]]
    for p in sorted(additions):
        entries.append({"path": p, "offset": 0, "size": 0, "md5": "", "flags": 0})

    cur_rel_ofs = pad16(orig_data_len)
    appended_chunks: list[bytes] = []
    if cur_rel_ofs > orig_data_len:
        appended_chunks.append(b"\x00" * (cur_rel_ofs - orig_data_len))

    new_entry_map: dict[str, tuple[int, int, str]] = {}
    for p in sorted(replacements):
        payload = replacements[p]
        md5_hex = hashlib.md5(payload).hexdigest()
        new_entry_map[p] = (cur_rel_ofs, len(payload), md5_hex)
        appended_chunks.append(payload)
        next_ofs = pad16(cur_rel_ofs + len(payload))
        if next_ofs > cur_rel_ofs + len(payload):
            appended_chunks.append(b"\x00" * (next_ofs - (cur_rel_ofs + len(payload))))
        cur_rel_ofs = next_ofs

    for p in sorted(additions):
        payload = additions[p]
        md5_hex = hashlib.md5(payload).hexdigest()
        new_entry_map[p] = (cur_rel_ofs, len(payload), md5_hex)
        appended_chunks.append(payload)
        next_ofs = pad16(cur_rel_ofs + len(payload))
        if next_ofs > cur_rel_ofs + len(payload):
            appended_chunks.append(b"\x00" * (next_ofs - (cur_rel_ofs + len(payload))))
        cur_rel_ofs = next_ofs

    table_parts = [struct.pack("<I", len(entries))]
    for e in entries:
        if e["path"] in new_entry_map:
            ofs, sz, md5_h = new_entry_map[e["path"]]
            table_parts.append(_serialize_entry(e["path"], ofs, sz, md5_h, e["flags"]))
        else:
            table_parts.append(_serialize_entry(e["path"], e["offset"], e["size"], e["md5"], e["flags"]))
    table_bytes = b"".join(table_parts)

    maj, min_, patch = idx["godot_version"]
    header_and_table_len = 96 + len(table_bytes)
    new_file_base = pad16(header_and_table_len)
    header_pad = b"\x00" * (new_file_base - header_and_table_len)
    header_bytes = (
        b"GDPC"
        + struct.pack("<4I", idx["format_version"], maj, min_, patch)
        + struct.pack("<IQ", idx["flags"], new_file_base)
        + idx["reserved"]
    )
    prefix_bytes = header_bytes + table_bytes + header_pad
    suffix_bytes = b"".join(appended_chunks)
    result_size = len(prefix_bytes) + orig_data_len + len(suffix_bytes)

    out_kpd.parent.mkdir(parents=True, exist_ok=True)
    with out_kpd.open("wb") as kf:
        kf.write(b"KPDIF001")
        kf.write(struct.pack("<QQ", 3, result_size))
        kf.write(b"\x01" + struct.pack("<Q", len(prefix_bytes)) + prefix_bytes)
        kf.write(b"\x00" + struct.pack("<QQ", orig_file_base, orig_data_len))
        kf.write(b"\x01" + struct.pack("<Q", len(suffix_bytes)) + suffix_bytes)

    kpd_sha = hashlib.sha256(out_kpd.read_bytes()).hexdigest()

    # Stream-compute final PCK SHA-256 (and write out_pck if requested)
    h = hashlib.sha256()
    dst_f = None
    try:
        if out_pck is not None:
            out_pck.parent.mkdir(parents=True, exist_ok=True)
            dst_f = out_pck.open("wb")
        h.update(prefix_bytes)
        if dst_f:
            dst_f.write(prefix_bytes)
        with orig_pck.open("rb") as sf:
            sf.seek(orig_file_base)
            rem = orig_data_len
            while rem > 0:
                chunk = sf.read(min(4 * 1024 * 1024, rem))
                h.update(chunk)
                if dst_f:
                    dst_f.write(chunk)
                rem -= len(chunk)
        h.update(suffix_bytes)
        if dst_f:
            dst_f.write(suffix_bytes)
    finally:
        if dst_f:
            dst_f.close()

    after_sha = h.hexdigest()
    return {
        "orig_size": orig_size,
        "result_size": result_size,
        "after_sha256": after_sha,
        "kpd_size": out_kpd.stat().st_size,
        "kpd_sha256": kpd_sha,
        "kpd_ratio_pct": round(out_kpd.stat().st_size / orig_size * 100.0, 2),
        "replaced_count": len(replacements),
        "added_count": len(additions),
    }
