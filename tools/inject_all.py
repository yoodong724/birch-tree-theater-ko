#!/usr/bin/env python3
"""Inject translated units, Korean fonts, ClueRTLabel hook, ParagraphAnswer layouts,
and localized .ctex images into Murder at the Birch Tree Theater .pck,
generating a minimal KPDIF001 delta and final-reread-v1 verification output.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import struct
import sys
from typing import Any

ADAPTER_DIR = pathlib.Path(__file__).resolve().parent
PROJECT_DIR = ADAPTER_DIR.parent
sys.path.insert(0, str(ADAPTER_DIR))

from ctex_codec import png_to_ctex
from font_and_scripts import (
    DEFAULT_SANS_SRC,
    DEFAULT_SERIF_SRC,
    build_subset_ttf,
    generate_clue_rt_label_gd,
    generate_custom_ui_gd,
)
from pck_delta import build_pck_and_delta, extract_pck_bytes, read_pck_index
from rsrc_codec import (
    V_ARRAY,
    V_FLOAT,
    V_PACKED_STRING_ARRAY,
    V_STRING,
    Variant,
    get_bundled_dict,
    iter_packed_scene_nodes,
    parse_rsrc,
    serialize_rsrc,
)

DEFAULT_PCK = pathlib.Path(
    r"C:\Program Files (x86)\Steam\steamapps\common\Murder at the Birch Tree Theater\Murder at the Birch Tree Theater.pck"
)

ALLOWED_BBCODE_RE = re.compile(
    r"\[/?(?:center|left|right|fill|b|i|u|s|p|wave|shake|fade|rainbow|tornado|pulse|color|font_size|font|indent|url|hint|img|table|cell|ul|ol)(?:[= ][^\]]*)?\]",
    re.IGNORECASE,
)
MARKUP_RE = re.compile(r"\{\{([^|{}]+)(?:\|([^{}]+))?\}\}")


def _set_node_prop_variant_idx(bundled: dict[str, Variant], target_node_idx: int, prop_name: str, new_pv_idx: int) -> None:
    names = bundled["names"].value
    nodes = bundled["nodes"].value
    ncount = bundled["node_count"].value
    i = 0
    for node_idx in range(ncount):
        pcount = nodes[i + 5]
        i += 6
        for _ in range(pcount):
            pn_idx = nodes[i] & 0xFFFFFF
            if node_idx == target_node_idx and 0 <= pn_idx < len(names) and names[pn_idx] == prop_name:
                # Preserve high flags if any (normally 0)
                flags = nodes[i + 1] & ~0xFFFFFF
                nodes[i + 1] = flags | new_pv_idx
                return
            i += 2
        gc = nodes[i]
        i += 1 + gc
    raise KeyError(f"Property {prop_name!r} not found on node {target_node_idx}")


def _swap_cross_hbox_leaf_nodes(bundled: dict[str, Variant], node_a: int, node_b: int) -> None:
    """Swap two leaf nodes across two HBoxContainers while keeping ALL other node indices invariant!

    Node A takes Node B's slot position AND parent; Node B takes Node A's slot position AND parent.
    """
    nodes = bundled["nodes"].value
    ncount = bundled["node_count"].value
    slices: list[tuple[int, int, list[int]]] = []
    i = 0
    for node_idx in range(ncount):
        start = i
        parent = nodes[i]
        pcount = nodes[i + 5]
        i += 6 + 2 * pcount
        gc = nodes[i]
        i += 1 + gc
        slices.append((node_idx, parent, list(nodes[start:i])))

    # Verify both are leaf nodes
    for nidx, parent, _ in slices:
        if parent in (node_a, node_b):
            raise ValueError(f"Cannot cross-swap non-leaf node {parent} (has child {nidx})")

    raw_a = list(slices[node_a][2])
    raw_b = list(slices[node_b][2])
    parent_a = raw_a[0]
    parent_b = raw_b[0]
    raw_a[0] = parent_b
    raw_b[0] = parent_a

    new_slices = [s[2] for s in slices]
    new_slices[node_a] = raw_b
    new_slices[node_b] = raw_a
    flat: list[int] = []
    for raw in new_slices:
        flat.extend(raw)
    bundled["nodes"].value = flat


def _reorder_hbox_children(bundled: dict[str, Variant], parent_node_idx: int, new_child_order: list[int]) -> None:
    """Reorder direct children of a container node inside PackedScene._bundled['nodes'].

    Godot instantiates sibling nodes in the order they appear in `_bundled['nodes']`.
    All reordered children must be leaf nodes (no descendants) or self-contained subtrees
    within the specified parent so parent indices remain valid!
    """
    nodes = bundled["nodes"].value
    ncount = bundled["node_count"].value
    # Parse node slices
    slices: list[tuple[int, int, int, list[int]]] = []  # (node_idx, parent, start, raw_ints)
    i = 0
    for node_idx in range(ncount):
        start = i
        parent = nodes[i]
        pcount = nodes[i + 5]
        i += 6 + 2 * pcount
        gc = nodes[i]
        i += 1 + gc
        slices.append((node_idx, parent, start, nodes[start:i]))

    # Verify target children exist and have no children of their own (leaf nodes)
    child_set = set(new_child_order)
    for nidx, parent, _, _ in slices:
        if parent in child_set:
            raise ValueError(f"Cannot reorder non-leaf node {parent} (has child {nidx})")
    orig_positions = [pos for pos, (nidx, parent, _, _) in enumerate(slices) if nidx in child_set]
    if len(orig_positions) != len(new_child_order):
        raise ValueError(f"Mismatch in reorder targets for parent {parent_node_idx}")
    by_nidx = {nidx: raw for nidx, _, _, raw in slices}
    # Place reordered slices into the exact same slot positions so no other node's index shifts!
    new_slices = [raw for _, _, _, raw in slices]
    for slot_pos, desired_nidx in zip(orig_positions, new_child_order):
        new_slices[slot_pos] = by_nidx[desired_nidx]
    flat: list[int] = []
    for raw in new_slices:
        flat.extend(raw)
    bundled["nodes"].value = flat


def _resolve_clue_markup(text: str, tile_map: dict[str, str], reveal_words: list[str], uid: str, warnings: list[str]) -> str:
    """Resolve {{display|ORIG_WORD}} -> {{display|KR_TILE}} and check reveal coverage."""
    found_keys: set[str] = set()

    def repl(m: re.Match[str]) -> str:
        disp = m.group(1)
        raw_key = m.group(2)
        if raw_key is None:
            # Check if display itself matches a translated tile value
            found_keys.add(disp.upper())
            return f"{{{{{disp}}}}}"
        k_up = raw_key.strip().upper()
        if k_up in tile_map:
            kr_tile = tile_map[k_up]
            found_keys.add(kr_tile.upper())
            return f"{{{{{disp}|{kr_tile}}}}}"
        # Maybe already Korean tile name
        if k_up in {v.upper() for v in tile_map.values()}:
            found_keys.add(k_up)
            return f"{{{{{disp}|{raw_key.strip()}}}}}"
        warnings.append(f"[{uid}] Unknown markup tile key {raw_key!r} (not in chapter tile_map)")
        return f"{{{{{disp}|{raw_key.strip()}}}}}"

    resolved = MARKUP_RE.sub(repl, text)

    # Check if all expected reveal_words are discoverable in resolved text
    for orig_rw in reveal_words:
        kr_rw = tile_map.get(orig_rw.upper(), orig_rw)
        if kr_rw.upper() in found_keys:
            continue
        if kr_rw.lower() in resolved.lower():
            continue
        warnings.append(
            f"[{uid}] Clue text missing reveal word {orig_rw!r} (translated tile: {kr_rw!r})"
        )
    return resolved


def _check_non_bbcode_brackets(uid: str, text: str, warnings: list[str]) -> None:
    stripped = ALLOWED_BBCODE_RE.sub("", text)
    if "[" in stripped or "]" in stripped:
        warnings.append(f"[{uid}] Non-BBCode square bracket detected (Text_enlarger strips [...]!): {stripped[:80]!r}")


def run_inject(
    orig_pck: pathlib.Path,
    catalog_path: pathlib.Path,
    locator_path: pathlib.Path,
    translations_path: pathlib.Path,
    out_kpd: pathlib.Path,
    out_pck: pathlib.Path | None = None,
    out_reread: pathlib.Path | None = None,
    layouts_path: pathlib.Path | None = None,
    images_dir: pathlib.Path | None = None,
    font_cache_dir: pathlib.Path | None = None,
    strict_clues: bool = False,
) -> dict[str, Any]:
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    loc_data = json.loads(locator_path.read_text(encoding="utf-8"))
    tr_doc = json.loads(translations_path.read_text(encoding="utf-8"))
    layouts = json.loads(layouts_path.read_text(encoding="utf-8")) if (layouts_path and layouts_path.exists()) else {}
    if layouts:
        total_reorders = sum(len(v.get("reorders", [])) for v in layouts.values() if isinstance(v, dict))
        total_swaps = sum(len(v.get("cross_swaps", [])) for v in layouts.values() if isinstance(v, dict))
        if total_reorders == 0 and total_swaps == 0:
            raise ValueError(
                f"Layouts file {layouts_path} contains 0 reorders and 0 cross_swaps "
                "(did you pass paragraph-layouts.json instead of paragraph-order-overrides.json?)"
            )
    paragraph_reorders_applied = 0
    paragraph_cross_swaps_applied = 0
    raw_label_overrides_applied = 0
    node_float_overrides_applied = 0
    first_name_notes_patched = 0
    FIRST_NAME_NOTE_KO = "인물 칸이 하나뿐일 때는\n성이 아니라 이름만 넣으세요."
    LEVEL_DATA_SAVE_REPAIR_HOOK = '''
func _klf_repair_paragraph_save(answer_node: Node, save_node: Array[WordTileData]) -> void:
	var n: int = answer_node.answer_array.size()
	if save_node.size() < n:
		return
	var klf_renames: Dictionary = {"차단": "봉쇄", "집에 머물렀다": "집에 머물기"}
	var klf_renamed: bool = false
	for i in range(n):
		var sd0: WordTileData = save_node[i]
		if sd0 != null and klf_renames.has(sd0.word_name):
			sd0.word_name = klf_renames[sd0.word_name]
			klf_renamed = true
	var cur_lvl: int = save_data.current_level
	var is_complete: bool = (cur_lvl >= 0 and cur_lvl < save_data.level_complete.size() and save_data.level_complete[cur_lvl])
	var has_mismatch: bool = false
	var all_correct: bool = true
	for i in range(n):
		var slot = answer_node.answer_array[i]
		var sd: WordTileData = save_node[i]
		if sd == null:
			all_correct = false
			continue
		if sd.word_type != slot.this_tile_data.word_type:
			has_mismatch = true
			all_correct = false
		else:
			var ok: bool = (sd.word_name == slot.check_word)
			if not ok and slot.alt_word_tile != null and sd.word_name == slot.alt_word_tile.check_word:
				ok = true
			if not ok:
				all_correct = false
	if is_complete and (has_mismatch or not all_correct):
		for i in range(n):
			save_node[i] = answer_node.answer_array[i].this_tile_data
		save_game()
		return
	if has_mismatch:
		var bad_idx: Array[int] = []
		for i in range(n):
			var sd: WordTileData = save_node[i]
			if sd != null and sd.word_type != answer_node.answer_array[i].this_tile_data.word_type:
				bad_idx.append(i)
		var cluster: Dictionary = {}
		for bi in bad_idx:
			for d in range(-2, 3):
				var j: int = bi + d
				if j >= 0 and j < n:
					cluster[j] = true
		var idxs: Array[int] = []
		for k in cluster.keys():
			idxs.append(int(k))
		idxs.sort()
		var pool: Array[WordTileData] = []
		for idx_k in idxs:
			if save_node[idx_k] != null:
				pool.append(save_node[idx_k])
			save_node[idx_k] = null
		var used: Array[bool] = []
		used.resize(pool.size())
		used.fill(false)
		for idx_k in idxs:
			var slot = answer_node.answer_array[idx_k]
			for p_i in range(pool.size()):
				if not used[p_i] and pool[p_i].word_type == slot.this_tile_data.word_type and pool[p_i].word_name == slot.check_word:
					save_node[idx_k] = pool[p_i]
					used[p_i] = true
					break
		for idx_k in idxs:
			if save_node[idx_k] != null:
				continue
			var slot = answer_node.answer_array[idx_k]
			for p_i in range(pool.size()):
				if not used[p_i] and pool[p_i].word_type == slot.this_tile_data.word_type:
					save_node[idx_k] = pool[p_i]
					used[p_i] = true
					break
		save_game()
		return
	if klf_renamed:
		save_game()
'''
    PARAGRAPH_PARTICLE_HOOK = '''
func _klf_make_particle_label(hbox: Control, txt: String) -> Label:
	for ch in hbox.get_children():
		if ch is Label:
			var dup: Label = ch.duplicate(0)
			dup.text = txt
			return dup
	var lbl := Label.new()
	lbl.text = txt
	return lbl

func _klf_apply_ko_particles() -> void:
	if level_manager == null:
		return
	var lvl: int = int(level_manager.level_number)
	var specs: Array = []
	match lvl:
		1:
			specs = [["replace", "after", "였으나,", "", 0]]
		2:
			specs = [["scare", "before", "을(를)", "", 0]]
		4:
			specs = [["frame", "before", "을(를)", "", 0]]
		6:
			specs = [["strangle", "before", "이(가)", "", 0]]
		7:
			specs = [["oust", "before", "의", "", 0], ["kill", "before", "이(가)", "", 2]]
		9:
			specs = [
				["kill", "before", "을", "himself", 0],
				["frame", "before", "혐의로", "", 0],
				["inspect", "before", "을", "", 0],
				["witness", "before", "하는 걸", "", 0],
			]
	if specs.is_empty():
		return
	for h in answer_holder:
		for row in h.get_children():
			var kids := row.get_children()
			for sp in specs:
				var target_name: String = sp[0]
				var pos_mode: String = sp[1]
				var txt: String = sp[2]
				var req_sib: String = sp[3]
				var req_cnt: int = sp[4]
				if req_cnt > 0 and kids.size() != req_cnt:
					continue
				if req_sib != "" and row.get_node_or_null(req_sib) == null:
					continue
				var slot := row.get_node_or_null(target_name)
				if slot == null:
					continue
				var lbl := _klf_make_particle_label(row, txt)
				var slot_idx := slot.get_index()
				row.add_child(lbl)
				if pos_mode == "before":
					row.move_child(lbl, slot_idx)
				else:
					row.move_child(lbl, slot_idx + 1)
'''

    locators: dict[str, dict[str, Any]] = loc_data["locators"]
    level_tiles_uids: dict[str, dict[str, str]] = loc_data["level_tiles"]

    tr_map: dict[str, str] = {}
    for row in tr_doc.get("translations", []):
        if row.get("target") is not None:
            tr_map[row["id"]] = row["target"]

    # Build per-level orig_upper -> translated tile map
    level_tile_tr: dict[int, dict[str, str]] = {}
    for lvl_str, word_to_uid in level_tiles_uids.items():
        lvl = int(lvl_str)
        m: dict[str, str] = {}
        for orig_up, uid in word_to_uid.items():
            if uid in tr_map:
                m[orig_up] = tr_map[uid]
        level_tile_tr[lvl] = m

    idx = read_pck_index(orig_pck)
    file_base = idx["file_base"]
    by_path = {e["path"]: e for e in idx["files"]}

    replacements: dict[str, bytes] = {}
    additions: dict[str, bytes] = {}
    warnings: list[str] = []

    # Group translated units by pck_path
    json_updates: dict[str, list[tuple[str, dict[str, Any], str]]] = {}
    gd_updates: dict[str, list[tuple[str, dict[str, Any], str]]] = {}
    scn_updates: dict[str, list[tuple[str, dict[str, Any], str]]] = {}

    for uid, target in tr_map.items():
        if uid not in locators:
            continue
        loc = locators[uid]
        _check_non_bbcode_brackets(uid, target, warnings)
        kind = loc["kind"]
        if kind == "item_json_word":
            json_updates.setdefault(loc["pck_path"], []).append((uid, loc, target))
        elif kind == "gdscript_literal":
            gd_updates.setdefault(loc["pck_path"], []).append((uid, loc, target))
        elif kind in ("scene_node_string", "scene_node_array_elem"):
            scn_updates.setdefault(loc["pck_path"], []).append((uid, loc, target))

    # 1. Inject item JSONs
    for pck_p, items in json_updates.items():
        raw_txt = extract_pck_bytes(orig_pck, file_base, by_path[pck_p]).decode("utf-8")
        cleaned = re.sub(r",\s*([}\]])", r"\1", raw_txt)
        data = json.loads(cleaned)
        for uid, loc, target in items:
            data[loc["json_key"]]["word_name"] = target
        replacements[pck_p] = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")

    # 2. Inject GDScript literals
    for pck_p, items in gd_updates.items():
        raw_txt = extract_pck_bytes(orig_pck, file_base, by_path[pck_p]).decode("utf-8")
        for uid, loc, target in items:
            orig_lit = loc["orig_literal"]
            esc_target = target.replace("\\", "\\\\").replace('"', '\\"')
            old_quoted = f'"{orig_lit}"'
            new_quoted = f'"{esc_target}"'
            if old_quoted not in raw_txt:
                warnings.append(f"[{uid}] GDScript literal {old_quoted} not found in {pck_p}")
            else:
                raw_txt = raw_txt.replace(old_quoted, new_quoted)
        if pck_p == "res://Levels/scripts/ParagraphAnswer.gd":
            hook_anchor = '\tanswer_holder.append_array(get_tree().get_nodes_in_group("AnswerHolder"))'
            assert hook_anchor in raw_txt, "ParagraphAnswer.gd hook anchor not found"
            raw_txt = raw_txt.replace(
                hook_anchor,
                hook_anchor + "\n\t_klf_apply_ko_particles()",
                1,
            ) + "\n" + PARAGRAPH_PARTICLE_HOOK
        replacements[pck_p] = raw_txt.encode("utf-8")

    # 2b. Patch res://global_scripts/level_data.gd to self-heal pre-reorder / version-migrated saves
    ld_path = "res://global_scripts/level_data.gd"
    ld_txt = extract_pck_bytes(orig_pck, file_base, by_path[ld_path]).decode("utf-8")
    ld_anchor = "\t\tif answer_node != null: #if there is a node held in answer_node, initialize it's filled/solved data"
    assert ld_anchor in ld_txt, "level_data.gd load_player_answers anchor not found"
    ld_txt = ld_txt.replace(
        ld_anchor,
        ld_anchor + "\n\t\t\tif e == 0:\n\t\t\t\t_klf_repair_paragraph_save(answer_node, save_node)",
        1,
    ) + "\n" + LEVEL_DATA_SAVE_REPAIR_HOOK
    replacements[ld_path] = ld_txt.encode("utf-8")

    # 2c. Patch res://pop_up_clue.gd so opening an InsetClue also disables sibling EnlargeControllers & ImageWords
    # (Fixes Godot GUI input order bug where a parent PopUpClue's hidden bottom-right EnlargeButton sits after
    # InsetClue in tree order and intercepts clicks on clue words inside the inset popup, e.g. Ch 7 Dan's knife!)
    puc_path = "res://pop_up_clue.gd"
    puc_txt = (
        replacements[puc_path].decode("utf-8")
        if puc_path in replacements
        else extract_pck_bytes(orig_pck, file_base, by_path[puc_path]).decode("utf-8")
    )
    puc_var_anchor = "var clues_i_disabled: Array[Control]"
    puc_reset_anchor = "\tclues_i_disabled.clear()"
    puc_disable_anchor = """\t\t\tif temp_grandparent.is_in_group("Clues"):
\t\t\t\ttemp_grandparent.mouse_filter = MOUSE_FILTER_IGNORE
\t\t\t\ttemp_grandparent.mouse_default_cursor_shape = Control.CURSOR_ARROW
\t\t\t\tclues_i_disabled.append(temp_grandparent)
\t\t\t\tprint (clues_i_disabled)"""
    assert puc_var_anchor in puc_txt, "pop_up_clue.gd var anchor not found"
    assert puc_reset_anchor in puc_txt, "pop_up_clue.gd reset anchor not found"
    assert puc_disable_anchor in puc_txt, "pop_up_clue.gd disable anchor not found"
    puc_txt = puc_txt.replace(
        puc_var_anchor,
        puc_var_anchor + "\nvar _klf_disabled_controls: Array = []",
        1,
    )
    puc_txt = puc_txt.replace(
        puc_reset_anchor,
        puc_reset_anchor + """
\tfor pair in _klf_disabled_controls:
\t\tvar ctrl = pair[0]
\t\tif is_instance_valid(ctrl):
\t\t\tctrl.mouse_filter = pair[1]
\t_klf_disabled_controls.clear()""",
        1,
    )
    puc_txt = puc_txt.replace(
        puc_disable_anchor,
        puc_disable_anchor + """
\t\t\telif temp_grandparent.is_in_group("EnlargeControllers") or temp_grandparent.is_in_group("ImageWords"):
\t\t\t\t_klf_disable_tree_mouse(temp_grandparent)""",
        1,
    ) + """
func _klf_disable_tree_mouse(node: Node) -> void:
\tif node is Control:
\t\t_klf_disabled_controls.append([node, node.mouse_filter])
\t\tnode.mouse_filter = Control.MOUSE_FILTER_IGNORE
\tfor ch in node.get_children():
\t\t_klf_disable_tree_mouse(ch)
"""
    replacements[puc_path] = puc_txt.encode("utf-8")

    # 3. Inject scenes (.scn/.res)
    # Also ensure any chapter scene whose item JSON was translated gets its WordTileData & reveal_words synced!
    # Map level -> scene pck_path from locators
    level_to_scn: dict[int, str] = {}
    for loc in locators.values():
        if loc.get("level") is not None and loc["kind"] == "scene_node_string":
            level_to_scn[loc["level"]] = loc["pck_path"]
    for lvl, tmap in level_tile_tr.items():
        if tmap and lvl in level_to_scn:
            scn_updates.setdefault(level_to_scn[lvl], [])

    node_idx_remap: dict[tuple[str, int], int] = {}

    for pck_p, items in scn_updates.items():
        raw_bytes = extract_pck_bytes(orig_pck, file_base, by_path[pck_p])
        doc = parse_rsrc(raw_bytes)
        bundled = get_bundled_dict(doc)
        assert bundled is not None, f"Scene without _bundled: {pck_p}"

        # Determine chapter level if any
        lvl = next((loc.get("level") for _, loc, _ in items if loc.get("level") is not None), None)
        if lvl is None:
            for k_lvl, sp in level_to_scn.items():
                if sp == pck_p:
                    lvl = k_lvl
                    break
        tmap = level_tile_tr.get(lvl, {}) if lvl is not None else {}

        # 3a. Sync internal WordTileData resources (AnswerSlot check_words)
        if tmap:
            for res in doc["resources"]:
                for p in res["props"]:
                    if p["name"] == "word_name" and p["value"].vtype == V_STRING:
                        w_up = p["value"].value.upper()
                        if w_up in tmap:
                            p["value"].value = tmap[w_up]

        # 3b. Sync reveal_words, AudioClue words_array, and Level 07 FirstName/LastName solution on nodes
        variants = bundled["variants"].value
        if tmap:
            for nidx, parent, nt, nn, prop_pairs, groups in list(iter_packed_scene_nodes(bundled)):
                for pn, pv_idx, pv in prop_pairs:
                    if pn in ("reveal_words", "words_array") and pv is not None:
                        if pv.vtype == V_PACKED_STRING_ARRAY:
                            new_arr = [tmap.get(w.upper(), w) for w in pv.value]
                            new_v = Variant(V_PACKED_STRING_ARRAY, new_arr, extra=[True] * len(new_arr))
                            new_idx = len(variants)
                            variants.append(new_v)
                            _set_node_prop_variant_idx(bundled, nidx, pn, new_idx)
                        elif pv.vtype == V_ARRAY:
                            new_items = [
                                Variant(V_STRING, tmap.get(x.value.upper(), x.value), extra=True) if x.vtype == V_STRING else x
                                for x in pv.value
                            ]
                            new_v = Variant(V_ARRAY, new_items, extra=pv.extra)
                            new_idx = len(variants)
                            variants.append(new_v)
                            _set_node_prop_variant_idx(bundled, nidx, pn, new_idx)
                    elif lvl == 7 and pn == "solution" and nn in ("FirstName", "LastName") and pv.vtype == V_STRING:
                        w_up = pv.value.upper()
                        if w_up in tmap:
                            new_v = Variant(V_STRING, tmap[w_up], extra=True)
                            new_idx = len(variants)
                            variants.append(new_v)
                            _set_node_prop_variant_idx(bundled, nidx, pn, new_idx)

        # 3c. Apply node text & subtitle array updates (Copy-on-Write!)
        array_batches: dict[tuple[int, str, int], dict[int, str]] = {}
        for uid, loc, target in items:
            if loc["kind"] == "scene_node_string":
                final_txt = target
                if loc.get("reveal_words"):
                    final_txt = _resolve_clue_markup(target, tmap, loc["reveal_words"], uid, warnings)
                new_v = Variant(V_STRING, final_txt, extra=True)
                new_idx = len(variants)
                variants.append(new_v)
                _set_node_prop_variant_idx(bundled, loc["node_idx"], loc["prop_name"], new_idx)
            elif loc["kind"] == "scene_node_array_elem":
                key = (loc["node_idx"], loc["prop_name"], loc["orig_variant_idx"])
                array_batches.setdefault(key, {})[loc["elem_idx"]] = target

        for (nidx, pname, orig_vidx), elem_map in array_batches.items():
            orig_v = variants[orig_vidx]
            if orig_v.vtype == V_PACKED_STRING_ARRAY:
                new_arr = list(orig_v.value)
                for ei, txt in elem_map.items():
                    new_arr[ei] = txt
                new_v = Variant(V_PACKED_STRING_ARRAY, new_arr, extra=[True] * len(new_arr))
            elif orig_v.vtype == V_ARRAY:
                new_items = list(orig_v.value)
                for ei, txt in elem_map.items():
                    new_items[ei] = Variant(V_STRING, txt, extra=True)
                new_v = Variant(V_ARRAY, new_items, extra=orig_v.extra)
            else:
                raise ValueError(f"Unexpected array variant type {orig_v.vtype}")
            new_idx = len(variants)
            variants.append(new_v)
            _set_node_prop_variant_idx(bundled, nidx, pname, new_idx)

        # 3d. Apply optional raw punctuation label overrides, float prop overrides, cross-HBox swaps, and HBoxContainer child reordering
        scene_key = f"level_0{lvl}" if lvl is not None else ""
        if scene_key in layouts:
            for float_nidx_str, prop_map in layouts[scene_key].get("node_float_overrides", {}).items():
                float_nidx = int(float_nidx_str)
                for prop_name, fval_num in prop_map.items():
                    new_v = Variant(V_FLOAT, struct.pack("<f", float(fval_num)), extra=None)
                    new_idx = len(variants)
                    variants.append(new_v)
                    _set_node_prop_variant_idx(bundled, float_nidx, prop_name, new_idx)
                    node_float_overrides_applied += 1
            for raw_nidx_str, new_txt in layouts[scene_key].get("raw_label_overrides", {}).items():
                raw_nidx = int(raw_nidx_str)
                new_v = Variant(V_STRING, new_txt, extra=True)
                new_idx = len(variants)
                variants.append(new_v)
                _set_node_prop_variant_idx(bundled, raw_nidx, "text", new_idx)
                raw_label_overrides_applied += 1
            ncount_now = bundled["node_count"].value
            orig_at_pos = list(range(ncount_now))
            for sw in layouts[scene_key].get("cross_swaps", []):
                a, b = sw["node_a"], sw["node_b"]
                _swap_cross_hbox_leaf_nodes(bundled, a, b)
                orig_at_pos[a], orig_at_pos[b] = orig_at_pos[b], orig_at_pos[a]
                paragraph_cross_swaps_applied += 1
            for reorder in layouts[scene_key].get("reorders", []):
                order = reorder["child_order"]
                _reorder_hbox_children(bundled, reorder["parent"], order)
                slots = sorted(order)
                old_orig = {pos: orig_at_pos[pos] for pos in slots}
                for slot_pos, desired_pos in zip(slots, order):
                    orig_at_pos[slot_pos] = old_orig[desired_pos]
                paragraph_reorders_applied += 1
            for cur_pos, orig_idx in enumerate(orig_at_pos):
                if cur_pos != orig_idx:
                    node_idx_remap[(pck_p, orig_idx)] = cur_pos

        # 3e. Patch any FirstNameNote.message property in this scene (uncovered custom @export var)
        for nidx_fn, _, _, nn_fn, prop_pairs_fn, _ in list(iter_packed_scene_nodes(bundled)):
            if nn_fn == "FirstNameNote":
                for pn_fn, _, pv_fn in prop_pairs_fn:
                    if pn_fn == "message" and pv_fn is not None and isinstance(pv_fn.value, str) and "only one slot" in pv_fn.value:
                        new_v = Variant(V_STRING, FIRST_NAME_NOTE_KO, extra=True)
                        new_idx = len(variants)
                        variants.append(new_v)
                        _set_node_prop_variant_idx(bundled, nidx_fn, "message", new_idx)
                        first_name_notes_patched += 1

        replacements[pck_p] = serialize_rsrc(doc)

    # 3f. Also patch first_name_note.scn base scene if not already in scn_updates
    for e_fn in idx["files"]:
        p_fn = e_fn["path"]
        if p_fn.endswith("first_name_note.scn") and p_fn not in replacements:
            doc_fn = parse_rsrc(extract_pck_bytes(orig_pck, file_base, e_fn))
            b_fn = get_bundled_dict(doc_fn)
            if b_fn is not None:
                v_fn = b_fn["variants"].value
                changed_fn = False
                for nidx_fn, _, _, nn_fn, prop_pairs_fn, _ in list(iter_packed_scene_nodes(b_fn)):
                    for pn_fn, _, pv_fn in prop_pairs_fn:
                        if pn_fn == "message" and pv_fn is not None and isinstance(pv_fn.value, str) and "only one slot" in pv_fn.value:
                            new_v = Variant(V_STRING, FIRST_NAME_NOTE_KO, extra=True)
                            new_idx = len(v_fn)
                            v_fn.append(new_v)
                            _set_node_prop_variant_idx(b_fn, nidx_fn, "message", new_idx)
                            first_name_notes_patched += 1
                            changed_fn = True
                if changed_fn:
                    replacements[p_fn] = serialize_rsrc(doc_fn)

    # 4. Inject Korean fonts + customUI.gd + extended ClueRTLabel.gd
    all_font_paths = sorted(
        e["path"][:-7]
        for e in idx["files"]
        if e["path"].startswith("res://Fonts/") and e["path"].endswith(".ttf.import")
    )
    extra_chars = (
        "".join(tr_map.values())
        + FIRST_NAME_NOTE_KO
        + "".join(
            t
            for v in layouts.values()
            if isinstance(v, dict)
            for t in v.get("raw_label_overrides", {}).values()
        )
        + PARAGRAPH_PARTICLE_HOOK
    )
    fcache = font_cache_dir or (PROJECT_DIR / "scratch" / "fonts")
    fcache.mkdir(parents=True, exist_ok=True)
    font_specs = [
        ("res://Fonts/kr_serif_regular.ttf", DEFAULT_SERIF_SRC, 400, fcache / "kr_serif_regular.ttf", 1180, 1020, -230),
        ("res://Fonts/kr_serif_bold.ttf", DEFAULT_SERIF_SRC, 700, fcache / "kr_serif_bold.ttf", 1180, 1020, -230),
        ("res://Fonts/kr_sans_regular.ttf", DEFAULT_SANS_SRC, 400, fcache / "kr_sans_regular.ttf", 1180, 1010, -220),
        ("res://Fonts/kr_sans_bold.ttf", DEFAULT_SANS_SRC, 700, fcache / "kr_sans_bold.ttf", 1180, 1010, -220),
        ("res://Fonts/kr_hand_regular.ttf", DEFAULT_SERIF_SRC, 400, fcache / "kr_hand_regular.ttf", 1280, 1010, -230),
    ]
    # Cache key includes metric version v2b so font subsetting refreshes cleanly
    chars_sig = hashlib.sha256(("v2b_metrics_1180_1280:" + "".join(sorted(set(extra_chars)))).encode("utf-8")).hexdigest()[:16]
    sig_file = fcache / "subset.sig"
    need_rebuild_fonts = (not sig_file.exists()) or (sig_file.read_text(encoding="utf-8").strip() != chars_sig) or any(not p.exists() for _, _, _, p, _, _, _ in font_specs)
    for res_p, src_f, wght, out_f, upm, asc, desc in font_specs:
        if need_rebuild_fonts:
            build_subset_ttf(src_f, out_f, weight=wght, extra_text=extra_chars, target_upm=upm, target_ascent=asc, target_descent=desc)
        additions[res_p] = out_f.read_bytes()
    if need_rebuild_fonts:
        sig_file.write_text(chars_sig, encoding="utf-8")

    replacements["res://global_scripts/customUI.gd"] = generate_custom_ui_gd(all_font_paths).encode("utf-8")
    replacements["res://Levels/scripts/ClueRTLabel.gd"] = generate_clue_rt_label_gd().encode("utf-8")

    # 5. Inject localized .ctex images if provided
    images_injected = 0
    if images_dir and images_dir.exists():
        # Map res://Textures/... -> .ctex path via .import files
        tex_to_ctex: dict[str, str] = {}
        for e in idx["files"]:
            if e["path"].startswith("res://Textures/") and e["path"].endswith(".import"):
                imp_txt = extract_pck_bytes(orig_pck, file_base, e).decode("utf-8", errors="replace")
                for ln in imp_txt.splitlines():
                    if ln.startswith("path="):
                        tex_to_ctex[e["path"][:-7]] = ln.split("=", 1)[1].strip().strip('"')
        for png_file in sorted(images_dir.rglob("*.png")):
            rel_posix = png_file.relative_to(images_dir).as_posix()
            res_tex = "res://Textures/" + rel_posix
            if res_tex not in tex_to_ctex:
                warnings.append(f"Localized image {rel_posix} has no matching texture in PCK")
                continue
            ctex_p = tex_to_ctex[res_tex]
            orig_ctex = extract_pck_bytes(orig_pck, file_base, by_path[ctex_p])
            replacements[ctex_p] = png_to_ctex(orig_ctex, png_file, lossless=False, quality=92)
            images_injected += 1

    if strict_clues and warnings:
        raise RuntimeError("Strict clue/bracket checks failed:\n" + "\n".join(warnings[:20]))

    # 6. Build append-only PCK and KPDIF001 delta
    delta_info = build_pck_and_delta(orig_pck, replacements, additions, out_kpd, out_pck=out_pck)

    # 7. Final resource reread directly from rebuilt PCK (or replacements buffer)
    if out_reread is not None:
        reread_entries = []
        check_pck = out_pck if (out_pck and out_pck.exists()) else None
        reread_idx = read_pck_index(check_pck) if check_pck else None
        reread_by_path = {e["path"]: e for e in reread_idx["files"]} if reread_idx else {}

        def get_final_bytes(pck_p: str) -> bytes:
            if check_pck:
                return extract_pck_bytes(check_pck, reread_idx["file_base"], reread_by_path[pck_p])
            if pck_p in replacements:
                return replacements[pck_p]
            return extract_pck_bytes(orig_pck, file_base, by_path[pck_p])

        parsed_scn_cache: dict[str, dict[int, dict[str, Any]]] = {}
        parsed_json_cache: dict[str, dict[str, Any]] = {}
        parsed_gd_cache: dict[str, str] = {}

        for u in catalog["units"]:
            uid = u["id"]
            if uid not in tr_map:
                continue
            loc = locators[uid]
            kind = loc["kind"]
            pck_p = loc["pck_path"]
            actual_text = ""
            if kind == "item_json_word":
                if pck_p not in parsed_json_cache:
                    raw_t = get_final_bytes(pck_p).decode("utf-8")
                    parsed_json_cache[pck_p] = json.loads(re.sub(r",\s*([}\]])", r"\1", raw_t))
                actual_text = parsed_json_cache[pck_p][loc["json_key"]]["word_name"]
            elif kind == "gdscript_literal":
                if pck_p not in parsed_gd_cache:
                    parsed_gd_cache[pck_p] = get_final_bytes(pck_p).decode("utf-8")
                expected_t = tr_map[uid]
                esc_t = expected_t.replace("\\", "\\\\").replace('"', '\\"')
                actual_text = expected_t if f'"{esc_t}"' in parsed_gd_cache[pck_p] else "<MISSING_IN_GD>"
            elif kind in ("scene_node_string", "scene_node_array_elem"):
                if pck_p not in parsed_scn_cache:
                    doc2 = parse_rsrc(get_final_bytes(pck_p))
                    b2 = get_bundled_dict(doc2)
                    nmap: dict[int, dict[str, Any]] = {}
                    for nidx2, _, _, _, ppairs2, _ in iter_packed_scene_nodes(b2):
                        nmap[nidx2] = {pn: pv for pn, _, pv in ppairs2}
                    parsed_scn_cache[pck_p] = nmap
                actual_nidx = node_idx_remap.get((pck_p, loc["node_idx"]), loc["node_idx"])
                pv = parsed_scn_cache[pck_p][actual_nidx][loc["prop_name"]]
                if kind == "scene_node_string":
                    actual_text = pv.value
                else:
                    ei = loc["elem_idx"]
                    actual_text = pv.value[ei] if pv.vtype == V_PACKED_STRING_ARRAY else pv.value[ei].value
                # Note: if clue markup {{disp|ORIG}} was resolved to {{disp|KR}}, report the adopted form if exact match on resolved
                if loc.get("reveal_words") and tr_map[uid] != actual_text:
                    lvl_i = loc.get("level")
                    tmap_i = level_tile_tr.get(lvl_i, {}) if lvl_i is not None else {}
                    expected_resolved = _resolve_clue_markup(tr_map[uid], tmap_i, loc["reveal_words"], uid, [])
                    if actual_text == expected_resolved:
                        actual_text = tr_map[uid]
            reread_entries.append({"id": uid, "text": actual_text, "location": f"{u['file']}#{u['pointer']}"})

        reread_doc = {
            "format": "korean-localization-framework/final-reread-v1",
            "media": "text",
            "source_revision": catalog["source_revision"],
            "entries": reread_entries,
        }
        out_reread.parent.mkdir(parents=True, exist_ok=True)
        out_reread.write_text(json.dumps(reread_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    result = {
        "ok": True,
        "translated_units_applied": len(tr_map),
        "images_injected": images_injected,
        "paragraph_reorders_applied": paragraph_reorders_applied,
        "paragraph_cross_swaps_applied": paragraph_cross_swaps_applied,
        "raw_label_overrides_applied": raw_label_overrides_applied,
        "node_float_overrides_applied": node_float_overrides_applied,
        "first_name_notes_patched": first_name_notes_patched,
        "warnings_count": len(warnings),
        "warnings": warnings[:30],
        "delta": delta_info,
    }
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return result


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--orig-pck", type=pathlib.Path, default=DEFAULT_PCK)
    ap.add_argument("--catalog", type=pathlib.Path, default=PROJECT_DIR / "work" / "catalog.json")
    ap.add_argument("--locator", type=pathlib.Path, default=PROJECT_DIR / "work" / "locator-map.json")
    ap.add_argument("--translations", type=pathlib.Path, required=True)
    ap.add_argument("--layouts", type=pathlib.Path, default=PROJECT_DIR / "work" / "paragraph-order-overrides.json")
    ap.add_argument("--images-dir", type=pathlib.Path, default=None)
    ap.add_argument("--font-cache", type=pathlib.Path, default=None)
    ap.add_argument("--out-kpd", type=pathlib.Path, required=True)
    ap.add_argument("--out-pck", type=pathlib.Path, default=None)
    ap.add_argument("--out-reread", type=pathlib.Path, default=None)
    ap.add_argument("--strict-clues", action="store_true")
    args = ap.parse_args()
    run_inject(
        orig_pck=args.orig_pck,
        catalog_path=args.catalog,
        locator_path=args.locator,
        translations_path=args.translations,
        out_kpd=args.out_kpd,
        out_pck=args.out_pck,
        out_reread=args.out_reread,
        layouts_path=args.layouts,
        images_dir=args.images_dir,
        font_cache_dir=args.font_cache,
        strict_clues=args.strict_clues,
    )


if __name__ == "__main__":
    main()
