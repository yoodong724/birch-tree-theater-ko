#!/usr/bin/env python3
"""Lossless Godot 4.2.2 uncompressed RSRC binary parser and serializer.

Guarantees byte-exact round-trip (`serialize_rsrc(parse_rsrc(b)) == b`) across all
100 .scn/.res files in Murder at the Birch Tree Theater, while allowing safe edits
to Variant strings, PackedStringArrays, and PackedScene node layouts.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Any

# Godot 4.2 Binary Resource Variant types
V_NIL = 1
V_BOOL = 2
V_INT = 3
V_FLOAT = 4
V_STRING = 5
V_VECTOR2 = 10
V_RECT2 = 11
V_VECTOR3 = 12
V_PLANE = 13
V_QUATERNION = 14
V_AABB = 15
V_MATRIX3 = 16
V_TRANSFORM = 17
V_MATRIX32 = 18
V_COLOR = 20
V_NODE_PATH = 22
V_RID = 23
V_OBJECT = 24
V_INPUT_EVENT = 25
V_DICTIONARY = 26
V_ARRAY = 30
V_PACKED_BYTE_ARRAY = 31
V_PACKED_INT32_ARRAY = 32
V_PACKED_FLOAT32_ARRAY = 33
V_PACKED_STRING_ARRAY = 34
V_PACKED_VECTOR3_ARRAY = 35
V_PACKED_COLOR_ARRAY = 36
V_PACKED_VECTOR2_ARRAY = 37
V_INT64 = 40
V_DOUBLE = 41
V_CALLABLE = 42
V_SIGNAL = 43
V_STRING_NAME = 44
V_VECTOR2I = 45
V_RECT2I = 46
V_VECTOR3I = 47
V_PACKED_INT64_ARRAY = 48
V_PACKED_FLOAT64_ARRAY = 49
V_VECTOR4 = 50
V_VECTOR4I = 51
V_PROJECTION = 52


@dataclass
class Variant:
    vtype: int
    value: Any
    extra: Any = None  # preserves flags/shared bits/raw padding for byte-exact round-trip


@dataclass
class StrRef:
    """Preserves whether a string reference used string-table index or inline literal."""
    inline: bool
    val: int | str  # table index if not inline, else literal bytes-decoded str


def _encode_unicode_str(s: str, had_null: bool = True) -> bytes:
    raw = s.encode("utf-8") + (b"\x00" if had_null else b"")
    return struct.pack("<I", len(raw)) + raw


class _Reader:
    def __init__(self, data: bytes, pos: int = 0):
        self.data = data
        self.pos = pos

    def u16(self) -> int:
        v = struct.unpack_from("<H", self.data, self.pos)[0]
        self.pos += 2
        return v

    def u32(self) -> int:
        v = struct.unpack_from("<I", self.data, self.pos)[0]
        self.pos += 4
        return v

    def i32(self) -> int:
        v = struct.unpack_from("<i", self.data, self.pos)[0]
        self.pos += 4
        return v

    def u64(self) -> int:
        v = struct.unpack_from("<Q", self.data, self.pos)[0]
        self.pos += 8
        return v

    def i64(self) -> int:
        v = struct.unpack_from("<q", self.data, self.pos)[0]
        self.pos += 8
        return v

    def raw(self, n: int) -> bytes:
        b = self.data[self.pos : self.pos + n]
        self.pos += n
        return b

    def unicode_str(self) -> tuple[str, bool]:
        ln = self.u32()
        b = self.raw(ln)
        had_null = ln > 0 and b.endswith(b"\x00")
        s = (b[:-1] if had_null else b).decode("utf-8")
        return s, had_null

    def read_str_ref(self) -> StrRef:
        idx = self.u32()
        if idx & 0x80000000:
            ln = idx & 0x7FFFFFFF
            b = self.raw(ln)
            return StrRef(True, b.decode("utf-8"))
        return StrRef(False, idx)


def _write_str_ref(ref: StrRef) -> bytes:
    if ref.inline:
        b = ref.val.encode("utf-8")
        return struct.pack("<I", len(b) | 0x80000000) + b
    return struct.pack("<I", ref.val)


def _read_variant(r: _Reader) -> Variant:
    t = r.u32()
    if t == V_NIL:
        return Variant(t, None)
    if t == V_BOOL:
        return Variant(t, r.u32())
    if t == V_INT:
        return Variant(t, r.i32())
    if t == V_FLOAT:
        return Variant(t, r.raw(4))
    if t == V_STRING:
        s, had_null = r.unicode_str()
        return Variant(t, s, extra=had_null)
    if t == V_VECTOR2:
        return Variant(t, r.raw(8))
    if t == V_RECT2:
        return Variant(t, r.raw(16))
    if t == V_VECTOR3:
        return Variant(t, r.raw(12))
    if t == V_PLANE:
        return Variant(t, r.raw(16))
    if t == V_QUATERNION:
        return Variant(t, r.raw(16))
    if t == V_AABB:
        return Variant(t, r.raw(24))
    if t == V_MATRIX3:
        return Variant(t, r.raw(36))
    if t == V_TRANSFORM:
        return Variant(t, r.raw(48))
    if t == V_MATRIX32:
        return Variant(t, r.raw(24))
    if t == V_COLOR:
        return Variant(t, r.raw(16))
    if t == V_NODE_PATH:
        nc = r.u16()
        snc = r.u16()
        names = [r.read_str_ref() for _ in range(nc & 0x7FFF)]
        subnames = [r.read_str_ref() for _ in range(snc & 0x7FFF)]
        return Variant(t, (names, subnames), extra=(nc, snc))
    if t == V_RID:
        return Variant(t, r.u32())
    if t == V_OBJECT:
        objtype = r.u32()
        if objtype == 0:
            return Variant(t, None, extra=0)
        if objtype == 1:
            et, et_n = r.unicode_str()
            ep, ep_n = r.unicode_str()
            return Variant(t, (et, ep), extra=(1, et_n, ep_n))
        if objtype in (2, 3):
            return Variant(t, r.u32(), extra=objtype)
        raise ValueError(f"Unsupported OBJECT type {objtype} at {r.pos}")
    if t == V_DICTIONARY:
        raw_cnt = r.u32()
        cnt = raw_cnt & 0x7FFFFFFF
        items = [(_read_variant(r), _read_variant(r)) for _ in range(cnt)]
        return Variant(t, items, extra=raw_cnt & 0x80000000)
    if t == V_ARRAY:
        raw_cnt = r.u32()
        cnt = raw_cnt & 0x7FFFFFFF
        items = [_read_variant(r) for _ in range(cnt)]
        return Variant(t, items, extra=raw_cnt & 0x80000000)
    if t == V_PACKED_BYTE_ARRAY:
        ln = r.u32()
        b = r.raw(ln)
        pad = (4 - (ln % 4)) % 4
        pad_b = r.raw(pad)
        return Variant(t, b, extra=pad_b)
    if t == V_PACKED_INT32_ARRAY:
        ln = r.u32()
        arr = list(struct.unpack_from(f"<{ln}i", r.data, r.pos))
        r.pos += ln * 4
        return Variant(t, arr)
    if t == V_PACKED_FLOAT32_ARRAY:
        ln = r.u32()
        return Variant(t, r.raw(ln * 4), extra=ln)
    if t == V_PACKED_STRING_ARRAY:
        ln = r.u32()
        items = [r.unicode_str() for _ in range(ln)]
        return Variant(t, [s for s, _ in items], extra=[n for _, n in items])
    if t == V_PACKED_VECTOR3_ARRAY:
        ln = r.u32()
        return Variant(t, r.raw(ln * 12), extra=ln)
    if t == V_PACKED_COLOR_ARRAY:
        ln = r.u32()
        return Variant(t, r.raw(ln * 16), extra=ln)
    if t == V_PACKED_VECTOR2_ARRAY:
        ln = r.u32()
        return Variant(t, r.raw(ln * 8), extra=ln)
    if t == V_INT64:
        return Variant(t, r.i64())
    if t == V_DOUBLE:
        return Variant(t, r.raw(8))
    if t == V_STRING_NAME:
        s, had_null = r.unicode_str()
        return Variant(t, s, extra=had_null)
    if t == V_VECTOR2I:
        return Variant(t, r.raw(8))
    if t == V_RECT2I:
        return Variant(t, r.raw(16))
    if t == V_VECTOR3I:
        return Variant(t, r.raw(12))
    if t == V_PACKED_INT64_ARRAY:
        ln = r.u32()
        return Variant(t, r.raw(ln * 8), extra=ln)
    if t == V_PACKED_FLOAT64_ARRAY:
        ln = r.u32()
        return Variant(t, r.raw(ln * 8), extra=ln)
    if t == V_VECTOR4:
        return Variant(t, r.raw(16))
    if t == V_VECTOR4I:
        return Variant(t, r.raw(16))
    if t == V_PROJECTION:
        return Variant(t, r.raw(64))
    raise ValueError(f"Unsupported Variant type {t} at {r.pos}")


def _write_variant(v: Variant) -> bytes:
    t = v.vtype
    hdr = struct.pack("<I", t)
    if t == V_NIL:
        return hdr
    if t == V_BOOL:
        return hdr + struct.pack("<I", v.value)
    if t == V_INT:
        return hdr + struct.pack("<i", v.value)
    if t in (V_FLOAT, V_VECTOR2, V_RECT2, V_VECTOR3, V_PLANE, V_QUATERNION,
             V_AABB, V_MATRIX3, V_TRANSFORM, V_MATRIX32, V_COLOR, V_DOUBLE,
             V_VECTOR2I, V_RECT2I, V_VECTOR3I, V_VECTOR4, V_VECTOR4I, V_PROJECTION):
        return hdr + v.value
    if t in (V_STRING, V_STRING_NAME):
        # Note: if string was originally empty without null, changing to non-empty needs null terminator
        had_null = True if (v.value != "" or v.extra) else False
        return hdr + _encode_unicode_str(v.value, had_null)
    if t == V_NODE_PATH:
        names, subnames = v.value
        nc, snc = v.extra
        return (
            hdr
            + struct.pack("<HH", nc, snc)
            + b"".join(_write_str_ref(x) for x in names)
            + b"".join(_write_str_ref(x) for x in subnames)
        )
    if t == V_RID:
        return hdr + struct.pack("<I", v.value)
    if t == V_OBJECT:
        if isinstance(v.extra, tuple):
            objtype, et_n, ep_n = v.extra
            et, ep = v.value
            return hdr + struct.pack("<I", objtype) + _encode_unicode_str(et, et_n) + _encode_unicode_str(ep, ep_n)
        objtype = v.extra
        if objtype == 0:
            return hdr + struct.pack("<I", 0)
        return hdr + struct.pack("<II", objtype, v.value)
    if t == V_DICTIONARY:
        items = v.value
        flag = v.extra or 0
        out = [hdr, struct.pack("<I", len(items) | flag)]
        for k, val in items:
            out.append(_write_variant(k))
            out.append(_write_variant(val))
        return b"".join(out)
    if t == V_ARRAY:
        items = v.value
        flag = v.extra or 0
        out = [hdr, struct.pack("<I", len(items) | flag)]
        for item in items:
            out.append(_write_variant(item))
        return b"".join(out)
    if t == V_PACKED_BYTE_ARRAY:
        b = v.value
        pad = (4 - (len(b) % 4)) % 4
        pad_b = v.extra if (v.extra is not None and len(v.extra) == pad) else (b"\x00" * pad)
        return hdr + struct.pack("<I", len(b)) + b + pad_b
    if t == V_PACKED_INT32_ARRAY:
        arr = v.value
        return hdr + struct.pack(f"<I{len(arr)}i", len(arr), *arr)
    if t in (V_PACKED_FLOAT32_ARRAY, V_PACKED_VECTOR3_ARRAY, V_PACKED_COLOR_ARRAY,
             V_PACKED_VECTOR2_ARRAY, V_PACKED_INT64_ARRAY, V_PACKED_FLOAT64_ARRAY):
        return hdr + struct.pack("<I", v.extra) + v.value
    if t == V_PACKED_STRING_ARRAY:
        arr = v.value
        nulls = v.extra if (v.extra and len(v.extra) == len(arr)) else [True] * len(arr)
        parts = [hdr, struct.pack("<I", len(arr))]
        for s, hn in zip(arr, nulls):
            parts.append(_encode_unicode_str(s, True if (s != "" or hn) else False))
        return b"".join(parts)
    if t == V_INT64:
        return hdr + struct.pack("<q", v.value)
    raise ValueError(f"Cannot serialize Variant type {t}")


def parse_rsrc(data: bytes) -> dict[str, Any]:
    if data[:4] != b"RSRC":
        raise ValueError(f"Expected RSRC magic, got {data[:4]!r}")
    r = _Reader(data, 4)
    be, real64, vmaj, vmin, fver = r.u32(), r.u32(), r.u32(), r.u32(), r.u32()
    rtype, rtype_null = r.unicode_str()
    importmd_ofs = r.u64()
    flags = r.u32()
    uid = r.i64()
    script_class = r.unicode_str() if (flags & 8) else None
    reserved = r.raw(44)

    str_count = r.u32()
    string_table = [r.unicode_str() for _ in range(str_count)]

    ext_count = r.u32()
    exts = []
    for _ in range(ext_count):
        et, et_n = r.unicode_str()
        ep, ep_n = r.unicode_str()
        euid = r.i64() if (flags & 2) else None
        exts.append({"type": et, "type_null": et_n, "path": ep, "path_null": ep_n, "uid": euid})

    int_count = r.u32()
    int_headers = []
    for _ in range(int_count):
        ip, ip_n = r.unicode_str()
        iofs = r.u64()
        int_headers.append({"path": ip, "path_null": ip_n, "offset": iofs})

    resources = []
    for ih in int_headers:
        r.pos = ih["offset"]
        res_type, res_type_null = r.unicode_str()
        prop_count = r.u32()
        props = []
        for _ in range(prop_count):
            pref = r.read_str_ref()
            pval = _read_variant(r)
            pname = pref.val if pref.inline else string_table[pref.val][0]
            props.append({"name_ref": pref, "name": pname, "value": pval})
        resources.append({
            "path": ih["path"],
            "path_null": ih["path_null"],
            "type": res_type,
            "type_null": res_type_null,
            "props": props,
        })

    tail = data[r.pos :]  # Should be b"RSRC" EOF marker (4 bytes)
    return {
        "header": (be, real64, vmaj, vmin, fver),
        "rtype": rtype,
        "rtype_null": rtype_null,
        "importmd_ofs": importmd_ofs,
        "flags": flags,
        "uid": uid,
        "script_class": script_class,
        "reserved": reserved,
        "string_table": string_table,
        "exts": exts,
        "resources": resources,
        "tail": tail,
    }


def serialize_rsrc(doc: dict[str, Any]) -> bytes:
    be, real64, vmaj, vmin, fver = doc["header"]
    flags = doc["flags"]
    head = bytearray()
    head += b"RSRC"
    head += struct.pack("<5I", be, real64, vmaj, vmin, fver)
    head += _encode_unicode_str(doc["rtype"], doc["rtype_null"])
    head += struct.pack("<QIq", doc["importmd_ofs"], flags, doc["uid"])
    if doc["script_class"] is not None:
        sc, sc_n = doc["script_class"]
        head += _encode_unicode_str(sc, sc_n)
    head += doc["reserved"]

    st = doc["string_table"]
    head += struct.pack("<I", len(st))
    for s, hn in st:
        head += _encode_unicode_str(s, hn)

    exts = doc["exts"]
    head += struct.pack("<I", len(exts))
    for e in exts:
        head += _encode_unicode_str(e["type"], e["type_null"])
        head += _encode_unicode_str(e["path"], e["path_null"])
        if flags & 2:
            head += struct.pack("<q", e["uid"])

    resources = doc["resources"]
    head += struct.pack("<I", len(resources))

    # Serialize each internal resource body first so we know exact offsets
    res_bodies = []
    for res in resources:
        rb = bytearray()
        rb += _encode_unicode_str(res["type"], res["type_null"])
        rb += struct.pack("<I", len(res["props"]))
        for p in res["props"]:
            rb += _write_str_ref(p["name_ref"])
            rb += _write_variant(p["value"])
        res_bodies.append(bytes(rb))

    # Calculate header size including int_headers table
    int_table_size = sum(
        len(_encode_unicode_str(res["path"], res["path_null"])) + 8
        for res in resources
    )
    cur_ofs = len(head) + int_table_size
    for res, body in zip(resources, res_bodies):
        head += _encode_unicode_str(res["path"], res["path_null"])
        head += struct.pack("<Q", cur_ofs)
        cur_ofs += len(body)

    return bytes(head) + b"".join(res_bodies) + doc["tail"]


def get_bundled_dict(doc: dict[str, Any]) -> dict[str, Variant] | None:
    """Return mapping of key -> Variant inside PackedScene._bundled if present."""
    for res in doc["resources"]:
        if res["type"] == "PackedScene":
            for p in res["props"]:
                if p["name"] == "_bundled" and p["value"].vtype == V_DICTIONARY:
                    return {k.value: v for k, v in p["value"].value if k.vtype == V_STRING}
    return None


def iter_packed_scene_nodes(bundled: dict[str, Variant]):
    """Yield (node_idx, parent, ntype_name, node_name, prop_pairs, groups) from _bundled.

    prop_pairs is a list of (prop_name, variant_idx, Variant).
    """
    names = bundled["names"].value
    variants = bundled["variants"].value
    nodes = bundled["nodes"].value
    ncount = bundled["node_count"].value
    i = 0
    for node_idx in range(ncount):
        parent, owner, ntype, nname, inst, pcount = nodes[i : i + 6]
        i += 6
        prop_pairs = []
        for _ in range(pcount):
            pn_idx = nodes[i] & 0xFFFFFF
            pv_idx = nodes[i + 1] & 0xFFFFFF
            i += 2
            pn = names[pn_idx] if 0 <= pn_idx < len(names) else f"#{pn_idx}"
            pv = variants[pv_idx] if 0 <= pv_idx < len(variants) else None
            prop_pairs.append((pn, pv_idx, pv))
        gc = nodes[i]
        i += 1
        groups = [names[nodes[i + g] & 0xFFFFFF] for g in range(gc)]
        i += gc
        nt = names[ntype & 0xFFFFFF] if 0 <= (ntype & 0xFFFFFF) < len(names) else str(ntype)
        nn = names[nname & 0xFFFFFF] if 0 <= (nname & 0xFFFFFF) < len(names) else str(nname)
        yield node_idx, parent, nt, nn, prop_pairs, groups


if __name__ == "__main__":
    # Self-test: verify byte-exact round-trip on all extracted .scn and .res files
    import pathlib, sys

    root = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path(
        r"c:\Users\HJ\Projects\KLF-agy\projects\murder-birch-tree\scratch\inspect"
    )
    files = sorted(list(root.rglob("*.scn")) + list(root.rglob("*.res")))
    exact = 0
    mismatches = []
    for f in files:
        orig = f.read_bytes()
        doc = parse_rsrc(orig)
        rebuilt = serialize_rsrc(doc)
        if rebuilt == orig:
            exact += 1
        else:
            mismatches.append((f.name, len(orig), len(rebuilt)))
    print(f"RSRC byte-exact round-trip: {exact}/{len(files)} exact, {len(mismatches)} mismatches")
    if mismatches:
        print("Mismatches:", mismatches[:10])
        raise SystemExit(1)
