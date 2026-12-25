#!/usr/bin/env python3
"""Extract all translatable units from Murder at the Birch Tree Theater .pck.

Outputs:
  - work/catalog.json       (l10n-toolbox/catalog-v1 compatible!)
  - work/locator-map.json   (exact PCK/RSRC/JSON/GDScript injection locators)
  - work/inventory.json     (korean-localization-framework/inventory-v1 full denominator)
  - work/paragraph-layouts.json (ParagraphAnswer node layouts for Korean word-order adjustment)
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import re
import sys
from typing import Any

ADAPTER_DIR = pathlib.Path(__file__).resolve().parent
PROJECT_DIR = ADAPTER_DIR.parent
FRAMEWORK_ROOT = PROJECT_DIR.parents[1]
sys.path.insert(0, str(ADAPTER_DIR))

from pck_delta import extract_pck_bytes, read_pck_index
from rsrc_codec import (
    V_ARRAY,
    V_PACKED_STRING_ARRAY,
    V_STRING,
    get_bundled_dict,
    iter_packed_scene_nodes,
    parse_rsrc,
)

DEFAULT_PCK = pathlib.Path(
    r"C:\Program Files (x86)\Steam\steamapps\common\Murder at the Birch Tree Theater\Murder at the Birch Tree Theater.pck"
)

# Active level item JSONs (exact match with global_scripts/level_data.gd)
ACTIVE_ITEM_JSONS = {
    0: "res://item JSONs/level_00_Prologue item data.json",
    1: "res://item JSONs/level_01_hello_girl item data.json",
    2: "res://item JSONs/level_02_cell_block_jazz item data.json",
    3: "res://item JSONs/level_03_cassimir item data.json",
    4: "res://item JSONs/level_04 swolley_tom item data.json",
    5: "res://item JSONs/level_05 BTT_gala item data.json",
    6: "res://item JSONs/level_06 trojans item data.json",
    7: "res://item JSONs/level_07 perfidy data.json",
    8: "res://item JSONs/level_08_bakery item data.json",
    9: "res://item JSONs/level_09_wuthering item data.json",
}

# Inactive/unused scenes & resources excluded from runtime
EXCLUDED_SCENE_HINTS = (
    "/old/",
    "/defunct/",
    "backup",
    "clue_board_template",
    "demo_game_over",
    "save_test_panel",
    "title_screen.tscn",  # replaced by title_screen_V2.tscn
    "ui_right.tscn",  # replaced by ui_right_V2.tscn
)

# GDScript hardcoded UI literals: (res_path, exact_literal, key_id, context_note)
GDSCRIPT_UI_STRINGS: list[tuple[str, str, str, str]] = [
    ("res://Levels/DEMOLabel.gd", "Version ", "demo_version_prefix", "타이틀 화면 버전 접두사"),
    ("res://Levels/scripts/09Solution.gd", "[center][b]CHAPTER 9: [wave]", "ch09_solution_header", "챕터 9 해결 헤더 BBCode"),
    ("res://Levels/scripts/GeneralAnswer.gd", "~ SOLVED ~", "solved_banner_general", "답안 섹션 해결 배너"),
    ("res://Levels/scripts/GeneralAnswer.gd", "One slot filled incorrectly", "one_wrong_general", "답안 1개 오답 안내"),
    ("res://Levels/scripts/GeneralAnswer.gd", "Two or more slots filled incorrectly", "two_wrong_general", "답안 2개 이상 오답 안내"),
    ("res://Levels/scripts/GridPuzzle.gd", "~ SOLVED ~", "solved_banner_grid", "그리드 퍼즐 해결 배너"),
    ("res://Levels/scripts/GridPuzzle.gd", "One slot filled incorrectly", "one_wrong_grid", "그리드 1개 오답 안내"),
    ("res://Levels/scripts/GridPuzzle.gd", "Two or more slots filled incorrectly", "two_wrong_grid", "그리드 2개 이상 오답 안내"),
    ("res://Levels/scripts/ParagraphAnswer.gd", "~ SOLVED ~", "solved_banner_para", "문단 답안 해결 배너"),
    ("res://Levels/scripts/ParagraphAnswer.gd", "One slot filled incorrectly", "one_wrong_para", "문단 답안 1개 오답 안내"),
    ("res://Levels/scripts/ParagraphAnswer.gd", "Two or more slots filled incorrectly", "two_wrong_para", "문단 답안 2개 이상 오답 안내"),
    ("res://Levels/scripts/level_manager.gd", "~ SOLVED ~", "solved_banner_lm", "레벨 매니저 해결 배너"),
    ("res://Levels/scripts/level_manager.gd", "Solve mode", "mode_solve", "풀이 모드 상태 표시 텍스트"),
    ("res://Levels/scripts/level_manager.gd", "Explore mode", "mode_explore", "탐색 모드 상태 표시 텍스트"),
    ("res://Levels/scripts/level_manager.gd", "Solve", "btn_solve", "추리 모드 전환 버튼 텍스트"),
    ("res://Levels/scripts/level_manager.gd", "Explore", "btn_explore", "탐색 모드 전환 버튼 텍스트"),
    ("res://pop_up_clue.gd", "A clue on the Solution Page has been updated.", "solution_clue_updated", "답안지 단서 갱신 알림 팝업"),
    ("res://Scripts/wordsFoundLabel.gd", "Found: ", "words_found_prefix", "발견한 단어 수 접두사"),
    ("res://Small Scenes/Font_selector.gd", "[center]EB Garamond (serif)[/center]", "font_opt_serif", "옵션 폰트 선택지 0 (명조)"),
    ("res://Small Scenes/Font_selector.gd", "[center]Carlito (sans serif)[/center]", "font_opt_sans", "옵션 폰트 선택지 1 (고딕)"),
    ("res://Small Scenes/color_blind.gd", "[center]Yes[center]", "opt_cb_yes", "색맹 보조 켜기"),
    ("res://Small Scenes/color_blind.gd", "[center]No[center]", "opt_cb_no", "색맹 보조 끄기"),
    ("res://Small Scenes/fullscreen_enabled_selector.gd", "[center]Yes[center]", "opt_fs_yes", "전체화면 켜기"),
    ("res://Small Scenes/fullscreen_enabled_selector.gd", "[center]No[center]", "opt_fs_no", "전체화면 끄기"),
    ("res://Small Scenes/helper_enabled.gd", "[center]Yes[center]", "opt_hlp_yes", "텍스트 확대기 켜기"),
    ("res://Small Scenes/helper_enabled.gd", "[center]No[center]", "opt_hlp_no", "텍스트 확대기 끄기"),
]

# Non-translatable placeholder/symbol-only strings in scenes
NON_TRANSLATABLE_EXACT = {
    "<word>",
    "word",
    " ",
    "  ",
    "-",
    "...",
    "~ SOLVED ~",  # dynamically overwritten by GDScript on solve (kept translated too? wait: let's translate scene default too or sync!)
}


def sha256_str(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def canonical_json_hash(obj: Any) -> str:
    raw = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def make_unit_id(file_key: str, pointer: str) -> str:
    return "u_" + hashlib.sha256((file_key + "\x00" + pointer).encode("utf-8")).hexdigest()[:24]


def detect_scene_group(orig_path: str) -> str:
    m = re.search(r"level_0(\d)", orig_path, re.IGNORECASE)
    if m:
        return f"level_0{m.group(1)}"
    low = orig_path.lower()
    if "level_select" in low:
        return "level_select"
    if "credits" in low:
        return "credits"
    if "finale" in low:
        return "finale"
    return "common_ui"


def is_translatable_text(val: str, orig_path: str = "") -> tuple[bool, str]:
    s = val.strip()
    if not s:
        return False, "empty_or_whitespace"
    if s in {"<word>", "A", "0", "1", "2", "3", "4", "5", "6", "7", "8", "9"}:
        return False, "placeholder_or_single_digit_dial"
    if s.lower() == "word" and "hint_panel" not in orig_path.lower() and "bottom_ui_full" not in orig_path.lower():
        return False, "placeholder_word_slot"
    if re.fullmatch(r"[\d\s\W_]+", s):
        return False, "digits_or_punctuation_only"
    if s.startswith(("res://", "user://", "http://", "https://")):
        return False, "path_or_url"
    if "Lorem ipsum" in s:
        return False, "editor_placeholder_lorem_ipsum"
    return True, ""


def extract_all(pck_path: pathlib.Path = DEFAULT_PCK) -> dict[str, Any]:
    idx = read_pck_index(pck_path)
    file_base = idx["file_base"]
    by_path = {e["path"]: e for e in idx["files"]}

    # Build exported .scn/.res -> original res:// path map from .remap files
    exp_to_orig: dict[str, str] = {}
    orig_to_exp: dict[str, str] = {}
    for e in idx["files"]:
        if e["path"].endswith(".remap"):
            txt = extract_pck_bytes(pck_path, file_base, e).decode("utf-8", errors="replace")
            for ln in txt.splitlines():
                if ln.startswith("path="):
                    exp_path = ln.split("=", 1)[1].strip().strip('"')
                    orig_path = e["path"][:-6]
                    exp_to_orig[exp_path] = orig_path
                    orig_to_exp[orig_path] = exp_path

    units: list[dict[str, Any]] = []
    locators: dict[str, dict[str, Any]] = {}
    inventory_items: list[dict[str, Any]] = []
    paragraph_layouts: dict[str, Any] = {}
    files_meta: list[dict[str, Any]] = []

    def add_unit(
        file_key: str,
        pointer: str,
        source: str,
        scene_id: str,
        note: str,
        locator: dict[str, Any],
        preserve_newlines: bool = False,
        tag_policy: str = "none",
    ):
        uid = make_unit_id(file_key, pointer)
        ctx = {
            "scene_id": scene_id,
            "speaker_id": None,
            "status": "unknown",
            "note": note,
            "blocking_questions": [],
            "max_chars": None,
        }
        constraints = {
            "placeholders": "none",
            "tag_policy": tag_policy,
            "preserve_newline_count": preserve_newlines,
            "max_chars": None,
        }
        units.append({
            "id": uid,
            "file": file_key,
            "pointer": pointer,
            "source": source,
            "source_hash": sha256_str(source),
            "context": ctx,
            "context_hash": canonical_json_hash(ctx),
            "constraints": constraints,
        })
        locators[uid] = locator
        inventory_items.append({
            "id": uid,
            "disposition": "translate",
            "location": f"{file_key}#{pointer}",
            "note": note[:120],
        })
        return uid

    def add_non_translate(item_id: str, disposition: str, reason: str, location: str):
        inventory_items.append({
            "id": item_id,
            "disposition": disposition,
            "reason": reason,
            "location": location,
        })

    def json_file_key(rel_key: str) -> str:
        return rel_key if rel_key.lower().endswith(".json") else rel_key + ".json"

    files_meta_seen: set[str] = set()
    def register_file(fk: str, raw_bytes: bytes):
        if fk not in files_meta_seen:
            files_meta_seen.add(fk)
            files_meta.append({"path": fk, "sha256": hashlib.sha256(raw_bytes).hexdigest(), "size": len(raw_bytes)})

    # 1. Extract active item JSONs (word tiles for chapters 00..09)
    level_tiles: dict[int, dict[str, str]] = {}  # lvl -> {UPPER_WORD: uid}
    for lvl, res_path in sorted(ACTIVE_ITEM_JSONS.items()):
        entry = by_path[res_path]
        raw_bytes = extract_pck_bytes(pck_path, file_base, entry)
        rel_key = json_file_key(res_path[6:])
        register_file(rel_key, raw_bytes)
        raw_txt = raw_bytes.decode("utf-8")
        cleaned = re.sub(r",\s*([}\]])", r"\1", raw_txt)
        data = json.loads(cleaned)
        level_tiles[lvl] = {}
        for k, obj in data.items():
            wname = obj["word_name"]
            wtype = obj.get("word_type", "unknown")
            uid = add_unit(
                file_key=rel_key,
                pointer=f"/{k}/word_name",
                source=wname,
                scene_id=f"level_0{lvl}",
                note=f"Word tile (chapter 0{lvl}, type={wtype}). Synced automatically to AnswerSlots & reveal_words.",
                locator={
                    "kind": "item_json_word",
                    "pck_path": res_path,
                    "level": lvl,
                    "json_key": k,
                    "word_type": wtype,
                    "orig_upper": wname.upper(),
                },
            )
            level_tiles[lvl][wname.upper()] = uid

    # Exclude duplicate unused item JSON
    unused_json = "res://item JSONs/level_05 item_gala data.json"
    if unused_json in by_path:
        add_non_translate(
            make_unit_id(unused_json[6:], "/file"),
            "excluded",
            "level_data.gd에서 참조하지 않는 챕터 5 중복 백업 JSON",
            unused_json,
        )

    # 2. Extract GDScript hardcoded UI strings
    for res_path, literal, key_id, note in GDSCRIPT_UI_STRINGS:
        entry = by_path[res_path]
        raw_bytes = extract_pck_bytes(pck_path, file_base, entry)
        rel_key = json_file_key(res_path[6:])
        register_file(rel_key, raw_bytes)
        raw_txt = raw_bytes.decode("utf-8")
        assert f'"{literal}"' in raw_txt, f"Literal {literal!r} not found in {res_path}"
        add_unit(
            file_key=rel_key,
            pointer=f"/gd/{key_id}",
            source=literal,
            scene_id="common_ui",
            note=f"GDScript UI literal: {note}",
            locator={
                "kind": "gdscript_literal",
                "pck_path": res_path,
                "key_id": key_id,
                "orig_literal": literal,
            },
        )

    # 3. Extract active .scn / .res resources
    active_tex_refs: set[str] = set()
    all_rsrc_entries = sorted(
        [e for e in idx["files"] if e["path"].endswith((".scn", ".res"))],
        key=lambda x: exp_to_orig.get(x["path"], x["path"]),
    )

    for entry in all_rsrc_entries:
        pck_p = entry["path"]
        orig_p = exp_to_orig.get(pck_p, pck_p)
        rel_key = orig_p[6:] if orig_p.startswith("res://") else orig_p

        if any(h in orig_p.lower() for h in EXCLUDED_SCENE_HINTS):
            add_non_translate(
                make_unit_id(rel_key, "/scene"),
                "excluded",
                "미사용/구버전/백업/템플릿/데모 씬으로 실게임에서 로드되지 않음",
                orig_p,
            )
            continue

        raw_bytes = extract_pck_bytes(pck_path, file_base, entry)
        rel_key = json_file_key(rel_key)
        register_file(rel_key, raw_bytes)
        doc = parse_rsrc(raw_bytes)
        scene_group = detect_scene_group(orig_p)
        lvl_num = int(scene_group[-1]) if scene_group.startswith("level_0") else None

        for ext in doc["exts"]:
            if ext["type"] == "Texture2D" or ext["path"].endswith((".png", ".jpg", ".webp")):
                active_tex_refs.add(ext["path"])

        bundled = get_bundled_dict(doc)
        if bundled is None:
            continue

        nodes_info = list(iter_packed_scene_nodes(bundled))
        node_by_idx = {n[0]: n for n in nodes_info}

        # Map PopUpClue node_idx -> its reveal_words list so child ClueRTLabel knows its clickable words!
        popup_reveal_words: dict[int, list[str]] = {}
        for nidx, parent, nt, nn, prop_pairs, groups in nodes_info:
            for pn, pv_idx, pv in prop_pairs:
                if pn == "reveal_words" and pv is not None:
                    if pv.vtype == V_PACKED_STRING_ARRAY:
                        popup_reveal_words[nidx] = list(pv.value)
                    elif pv.vtype == V_ARRAY:
                        popup_reveal_words[nidx] = [x.value for x in pv.value if x.vtype == V_STRING]

        # Record ParagraphAnswer layouts for chapter scenes
        if lvl_num is not None:
            pa_nodes = [n[0] for n in nodes_info if "AnswerHolder" in n[5] or n[3] == "ParagraphAnswer"]
            if pa_nodes:
                pa_rows: list[dict[str, Any]] = []
                for nidx, parent, nt, nn, prop_pairs, groups in nodes_info:
                    cur = parent
                    in_pa = False
                    while cur >= 0 and cur in node_by_idx:
                        if cur in pa_nodes:
                            in_pa = True
                            break
                        cur = node_by_idx[cur][1]
                    if not in_pa:
                        continue
                    pdict = {pn: (pv_idx, pv) for pn, pv_idx, pv in prop_pairs}
                    if "text" in pdict or "this_tile_data" in pdict or "ParagraphAnswerTiles" in groups:
                        item_rec: dict[str, Any] = {
                            "node_idx": nidx,
                            "parent": parent,
                            "type": nt,
                            "name": nn,
                            "groups": groups,
                        }
                        if "text" in pdict and pdict["text"][1].vtype == V_STRING:
                            item_rec["text"] = pdict["text"][1].value
                        if "this_tile_data" in pdict and pdict["this_tile_data"][1].extra == 2:
                            res_i = pdict["this_tile_data"][1].value
                            w_prop = next((p["value"].value for p in doc["resources"][res_i]["props"] if p["name"] == "word_name"), None)
                            item_rec["slot_word"] = w_prop
                        pa_rows.append(item_rec)
                paragraph_layouts[scene_group] = {"orig_path": orig_p, "pck_path": pck_p, "nodes": pa_rows}

        # Identify external resource index of ClueRTLabel.gd if used in this scene
        clue_rt_ext_indices = {
            ei for ei, ext in enumerate(doc["exts"])
            if ext["path"].endswith("ClueRTLabel.gd")
        }

        # Extract translatable properties from nodes
        for nidx, parent, nt, nn, prop_pairs, groups in nodes_info:
            # Check if this node uses ClueRTLabel.gd
            is_clue_rt = False
            for pn, _, pv in prop_pairs:
                if pn == "script" and pv is not None and pv.vtype == 24 and pv.extra == 3 and pv.value in clue_rt_ext_indices:
                    is_clue_rt = True
                    break

            # Find nearest ancestor reveal_words ONLY if this node is a ClueRTLabel
            inherited_reveals: list[str] = []
            if is_clue_rt:
                cur = parent
                while cur >= 0 and cur in node_by_idx:
                    if cur in popup_reveal_words:
                        inherited_reveals = popup_reveal_words[cur]
                        break
                    cur = node_by_idx[cur][1]

            # Build readable node path
            path_parts = [nn]
            cur = parent
            while cur >= 0 and cur in node_by_idx:
                path_parts.append(node_by_idx[cur][3])
                cur = node_by_idx[cur][1]
            node_path = "/".join(reversed(path_parts))

            for pn, pv_idx, pv in prop_pairs:
                if pv is None:
                    continue
                if pn == "text" and pv.vtype == V_STRING:
                    val = pv.value
                    # Skip hidden editor Label duplicate if a sibling RichTextLabel has identical/clue text?
                    # Wait: check if both Label and RichTextLabel are visible! Never skip silently — extract ALL!
                    ok, reason = is_translatable_text(val, orig_p)
                    if not ok:
                        add_non_translate(
                            make_unit_id(rel_key, f"/n{nidx}/text"),
                            "keep_source",
                            f"비번역 노드 텍스트 ({reason}): {val[:40]!r}",
                            f"{orig_p} :: {node_path}",
                        )
                        continue
                    note_parts = [f"Node `{node_path}` ({nt})"]
                    if inherited_reveals:
                        note_parts.append(f"CLICKABLE_WORDS={inherited_reveals} (use {{{{표시어|원문단어}}}} if inflected)")
                    if "ParagraphAnswer" in node_path or "AnswerHolder" in node_path:
                        note_parts.append("ANSWER_SHEET_TEXT")
                    add_unit(
                        file_key=rel_key,
                        pointer=f"/n{nidx}/text",
                        source=val,
                        scene_id=scene_group,
                        note=" | ".join(note_parts),
                        locator={
                            "kind": "scene_node_string",
                            "pck_path": pck_p,
                            "orig_path": orig_p,
                            "node_idx": nidx,
                            "prop_name": "text",
                            "orig_variant_idx": pv_idx,
                            "node_path": node_path,
                            "reveal_words": inherited_reveals,
                            "level": lvl_num,
                        },
                    )
                elif pn == "text_array" and pv.vtype in (V_PACKED_STRING_ARRAY, V_ARRAY):
                    elems = pv.value if pv.vtype == V_PACKED_STRING_ARRAY else [x.value for x in pv.value]
                    for ei, val in enumerate(elems):
                        if not isinstance(val, str):
                            continue
                        ok, reason = is_translatable_text(val, orig_p)
                        if not ok:
                            add_non_translate(
                                make_unit_id(rel_key, f"/n{nidx}/text_array/{ei}"),
                                "keep_source",
                                f"빈 자막 항목 ({reason})",
                                f"{orig_p} :: {node_path}[{ei}]",
                            )
                            continue
                        add_unit(
                            file_key=rel_key,
                            pointer=f"/n{nidx}/text_array/{ei}",
                            source=val,
                            scene_id=scene_group,
                            note=f"Subtitle `{node_path}` [{ei}/{len(elems)}]",
                            locator={
                                "kind": "scene_node_array_elem",
                                "pck_path": pck_p,
                                "orig_path": orig_p,
                                "node_idx": nidx,
                                "prop_name": "text_array",
                                "orig_variant_idx": pv_idx,
                                "elem_idx": ei,
                                "node_path": node_path,
                                "level": lvl_num,
                            },
                        )
                elif pn in ("solution", "dial_solution") and pv.vtype == V_STRING:
                    # Keypad numbers, alphabet locks (HANS, OXIK, MASONWATER), or Level 07 name tiles
                    if lvl_num == 7 and nn in ("FirstName", "LastName"):
                        add_non_translate(
                            make_unit_id(rel_key, f"/n{nidx}/{pn}"),
                            "keep_source",
                            f"챕터 7 그리드 이름 답안({pv.value}): inject 시 item JSON 단어 타일 번역으로 자동 동기화",
                            f"{orig_p} :: {node_path}",
                        )
                    else:
                        add_non_translate(
                            make_unit_id(rel_key, f"/n{nidx}/{pn}"),
                            "keep_source",
                            f"숫자 키패드/영문 알파벳 다이얼 퍼즐 정답({pv.value}): 게임 메커니즘 유지(단서에 원문 철자 병기)",
                            f"{orig_p} :: {node_path}",
                        )

    # 4. Classify all textures in PCK for Module F inventory completeness
    all_tex_imports = sorted(e["path"] for e in idx["files"] if e["path"].startswith("res://Textures/") and e["path"].endswith(".import"))
    tex_summary = {"translate_candidate": 0, "keep_source": 0, "excluded": 0}
    for imp_p in all_tex_imports:
        tex_p = imp_p[:-7]  # res://Textures/...
        rel_tex = tex_p[6:]
        tid = make_unit_id(rel_tex, "/texture")
        if tex_p not in active_tex_refs:
            add_non_translate(tid, "excluded", "활성 씬에서 참조하지 않는 미사용 텍스처", tex_p)
            tex_summary["excluded"] += 1
            continue
        # Preliminary disposition: cast portraits, Solutions, codas, SFX/icons/effects, cursors/lights have no translatable text
        low = tex_p.lower()
        if any(seg in low for seg in (
            "/cast/", "/solutions/", "/codas/", "/web link icons/", "/icons/", "/effects/",
            "/crucible_title/", "chalk_man", "curtain", "spotlight", "floor", "shadow", "viewport",
            "background", "clue_light", "puc_light", "mouse_", "arrow", "mask_", "sash_", "weapon_",
            "portrait_hide", "enlarge_icon", "left_click", "play_pause", "poster_backing",
        )):
            add_non_translate(tid, "keep_source", "문자 없는 일러스트·초상화·배경·아이콘 텍스처", tex_p)
            tex_summary["keep_source"] += 1
        else:
            # Mark as deferred_or_audit? Wait: inventory-v1 disposition for images will be managed in image-inventory.json!
            # Keeping text inventory focused on text catalog (so verify-coverage --inventory work/inventory.json matches work/merged.json 1:1!)
            # Record image candidates in separate work/image-inventory.json!
            tex_summary["translate_candidate"] += 1

    # Assemble standard l10n-toolbox/catalog-v1
    catalog_core = {
        "format": "l10n-toolbox/catalog-v1",
        "adapter": "json-object-v1",
        "selection": {
            "files": [f["path"] for f in files_meta],
            "include_prefixes": [""],
            "exclude_prefixes": [],
            "context": {},
            "constraints": {
                "placeholders": "none",
                "tag_policy": "none",
                "preserve_newline_count": False,
                "max_chars": None,
            },
        },
        "files": files_meta,
        "units": units,
        "skipped_arrays": [],
        "excluded_strings": [],
    }
    source_revision = canonical_json_hash(catalog_core)
    catalog = {**catalog_core, "source_revision": source_revision}

    # Build text-only inventory.json aligned 1:1 with catalog.json + excluded text scenes
    text_inventory_items = [it for it in inventory_items if not it["location"].startswith("res://Textures/")]
    inventory = {
        "format": "korean-localization-framework/inventory-v1",
        "media": "text",
        "source_revision": source_revision,
        "notes": "Murder at the Birch Tree Theater 전체 텍스트 분모 (활성 86개 씬/리소스 + 실사용 10개 item JSON + GDScript UI). 이미지는 work/image-inventory.json에서 별도 관리.",
        "items": text_inventory_items,
    }

    # Build image-candidates list for Module F visual audit
    image_candidates = []
    for imp_p in all_tex_imports:
        tex_p = imp_p[:-7]
        if tex_p not in active_tex_refs:
            continue
        low = tex_p.lower()
        if not any(seg in low for seg in (
            "/cast/", "/solutions/", "/codas/", "/web link icons/", "/icons/", "/effects/",
            "/crucible_title/", "chalk_man", "curtain", "spotlight", "floor", "shadow", "viewport",
            "background", "clue_light", "puc_light", "mouse_", "arrow", "mask_", "sash_", "weapon_",
            "portrait_hide", "enlarge_icon", "left_click", "play_pause", "poster_backing",
        )):
            image_candidates.append(tex_p)

    work_dir = PROJECT_DIR / "work"
    work_dir.mkdir(parents=True, exist_ok=True)
    (work_dir / "catalog.json").write_text(json.dumps(catalog, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (work_dir / "locator-map.json").write_text(
        json.dumps({"source_revision": source_revision, "level_tiles": level_tiles, "locators": locators}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (work_dir / "inventory.json").write_text(json.dumps(inventory, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (work_dir / "paragraph-layouts.json").write_text(json.dumps(paragraph_layouts, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (work_dir / "image-candidates.json").write_text(json.dumps(image_candidates, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # Summary stats
    by_scene: dict[str, int] = {}
    words_by_scene: dict[str, int] = {}
    for u in units:
        sid = u["context"]["scene_id"]
        by_scene[sid] = by_scene.get(sid, 0) + 1
        words_by_scene[sid] = words_by_scene.get(sid, 0) + len(u["source"].split())
    summary = {
        "source_revision": source_revision,
        "total_translate_units": len(units),
        "total_words": sum(words_by_scene.values()),
        "total_text_inventory": len(text_inventory_items),
        "units_by_scene": by_scene,
        "words_by_scene": words_by_scene,
        "image_candidates_count": len(image_candidates),
        "tex_summary": tex_summary,
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return summary


if __name__ == "__main__":
    extract_all()
