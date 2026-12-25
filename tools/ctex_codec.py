#!/usr/bin/env python3
"""Godot 4.2.2 GST2 WebP .ctex extractor and injector."""
from __future__ import annotations

import io
import pathlib
import struct
from PIL import Image


def ctex_to_png(ctex_bytes: bytes, out_png: pathlib.Path) -> tuple[int, int]:
    if ctex_bytes[:4] != b"GST2":
        raise ValueError(f"Expected GST2 magic, got {ctex_bytes[:4]!r}")
    data_format = struct.unpack_from("<I", ctex_bytes, 36)[0]
    if data_format != 2:
        raise ValueError(f"Unsupported CTEX data_format {data_format} (expected 2=WEBP)")
    webp_len = struct.unpack_from("<I", ctex_bytes, 52)[0]
    webp_data = ctex_bytes[56 : 56 + webp_len]
    im = Image.open(io.BytesIO(webp_data))
    out_png.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_png)
    return im.size


def png_to_ctex(orig_ctex_bytes: bytes, png_path: pathlib.Path, lossless: bool = False, quality: int = 92) -> bytes:
    if orig_ctex_bytes[:4] != b"GST2":
        raise ValueError(f"Expected GST2 magic, got {orig_ctex_bytes[:4]!r}")
    orig_w, orig_h = struct.unpack_from("<II", orig_ctex_bytes, 8)
    im = Image.open(png_path)
    if im.size != (orig_w, orig_h):
        im = im.resize((orig_w, orig_h), Image.Resampling.LANCZOS)
    # Match image format flags: 5 = RGBA8, 4 = RGB8
    img_fmt = struct.unpack_from("<I", orig_ctex_bytes, 48)[0]
    if img_fmt == 5 and im.mode != "RGBA":
        im = im.convert("RGBA")
    elif img_fmt == 4 and im.mode != "RGB":
        im = im.convert("RGB")

    buf = io.BytesIO()
    im.save(buf, format="WEBP", lossless=lossless, quality=quality, method=4)
    webp_bytes = buf.getvalue()
    return orig_ctex_bytes[:52] + struct.pack("<I", len(webp_bytes)) + webp_bytes
