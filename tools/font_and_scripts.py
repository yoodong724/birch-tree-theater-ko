#!/usr/bin/env python3
"""Korean font subsetter (OFL 1.1 Noto Serif/Sans KR) with vertical-metric & UPM tuning,
and safe GDScript runtime hooks (customUI.gd + ClueRTLabel.gd)."""
from __future__ import annotations

import pathlib
from fontTools.subset import Options, Subsetter
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

DEFAULT_SERIF_SRC = pathlib.Path(r"C:\Windows\Fonts\NotoSerifKR-VF.ttf")
DEFAULT_SANS_SRC = pathlib.Path(r"C:\Windows\Fonts\NotoSansKR-VF.ttf")


def collect_ksx1001_unicodes() -> set[int]:
    """Return KS X 1001 2,350 common Hangul syllables + ASCII + punctuation."""
    cps: set[int] = set()
    cps.update(range(0x0020, 0x007F))  # Basic Latin
    cps.update(range(0x00A0, 0x0100))  # Latin-1 Supplement
    cps.update(range(0x2000, 0x2070))  # General Punctuation
    cps.update(range(0x2190, 0x21A0))  # Arrows
    cps.update(range(0x25A0, 0x2600))  # Geometric Shapes
    cps.update(range(0x3000, 0x3040))  # CJK Symbols and Punctuation
    cps.update(range(0x3131, 0x318F))  # Hangul Compatibility Jamo
    for lead in range(0xB0, 0xC9):
        for trail in range(0xA1, 0xFF):
            try:
                ch = bytes([lead, trail]).decode("euc-kr")
                if len(ch) == 1:
                    cps.add(ord(ch))
            except UnicodeDecodeError:
                pass
    return cps


def build_subset_ttf(
    src_ttf: pathlib.Path,
    out_ttf: pathlib.Path,
    weight: int = 400,
    extra_text: str = "",
    target_upm: int = 1180,
    target_ascent: int = 1020,
    target_descent: int = -230,
) -> int:
    """Build static subset TTF with tuned UPM & vertical metrics so Korean line-height and
    visual glyph size match the original English fonts without overflowing text boxes.

    NotoSerifKR/NotoSansKR stock UPM=1000 has hhea=(1151, -286) = 1.437x line height and
    full-em square Hangul glyphs, causing ~30-40% vertical bloat over English fonts (~1.10x).
    Raising unitsPerEm (e.g., 1180 for serif/sans, 1280 for handwriting) scales glyphs cleanly
    without outline loss, while tuning hhea & OS/2 metrics (with USE_TYPO_METRICS) normalizes
    line-height to ~1.05x (0.97x for handwriting) while keeping Hangul y=[-118..851] unclipped.
    """
    unicodes = collect_ksx1001_unicodes()
    for ch in extra_text:
        if ord(ch) >= 0x20:
            unicodes.add(ord(ch))
    tt = TTFont(str(src_ttf))
    if "fvar" in tt:
        tt = instantiateVariableFont(tt, {"wght": weight}, inplace=True)
    opts = Options()
    opts.layout_features = ["*"]
    opts.name_IDs = ["*"]
    opts.notdef_outline = True
    subsetter = Subsetter(options=opts)
    subsetter.populate(unicodes=sorted(unicodes))
    subsetter.subset(tt)

    # Tune UPM and vertical metrics consistently across head, hhea, and OS/2
    tt["head"].unitsPerEm = int(target_upm)
    if "hhea" in tt:
        tt["hhea"].ascent = int(target_ascent)
        tt["hhea"].descent = int(target_descent)
        tt["hhea"].lineGap = 0
    if "OS/2" in tt:
        os2 = tt["OS/2"]
        os2.usWinAscent = int(target_ascent)
        os2.usWinDescent = abs(int(target_descent))
        os2.sTypoAscender = int(target_ascent)
        os2.sTypoDescender = int(target_descent)
        os2.sTypoLineGap = 0
        # Enable USE_TYPO_METRICS (bit 7) only when OS/2 table version >= 4
        if getattr(os2, "version", 0) >= 4:
            os2.fsSelection |= 0x0080

    out_ttf.parent.mkdir(parents=True, exist_ok=True)
    tt.save(str(out_ttf))
    return out_ttf.stat().st_size


def generate_custom_ui_gd(all_font_paths: list[str]) -> str:
    font_list_gd = ",\n\t".join(f'"{p}"' for p in sorted(all_font_paths))
    return f'''extends Node

var mouse_hand = preload("res://Textures/UI/mouse_hand.png")
var mouse_no = preload("res://Textures/UI/mouse_no.png")
var mouse_clue = preload("res://Textures/UI/mouse_clue.png")
var mouse_cursor = preload("res://Textures/UI/mouse_cursor.png")

var _kr_serif: FontFile
var _kr_serif_bold: FontFile
var _kr_sans: FontFile
var _kr_sans_bold: FontFile
var _kr_hand: FontFile
var _patched_fonts: Array = []
var _metric_cache: Dictionary = {{}}
var _metrics_synced: bool = false

const _HAND_HINTS := ["Caveat", "DancingScript", "ShadowsIntoLight", "Zeyada", "DawningofaNewDay", "Kalam", "AmaticSC", "ComingSoon", "ArchitectsDaughter", "GloriaHallelujah", "Rancho", "Charm", "EduTASBeginner", "PermanentMarker"]
const _SANS_HINTS := ["Carlito", "Roboto", "PTSans", "Inconsolata", "VT323", "Julius"]
const _BOLD_HINTS := ["Bold", "SemiBold", "Black", "Medium"]
const _ALL_FONT_PATHS := [
\t{font_list_gd}
]

func _init():
\t_setup_korean_fonts()

func _ready():
\tif not _metrics_synced:
\t\t_sync_fallback_metrics()

func _load_ttf(res_path: String) -> FontFile:
\tvar ff := FontFile.new()
\tif FileAccess.file_exists(res_path):
\t\tvar bytes := FileAccess.get_file_as_bytes(res_path)
\t\tif bytes.size() > 0:
\t\t\tff.data = bytes
\treturn ff

func _pick_fallback_key(path: String) -> String:
\tfor h in _HAND_HINTS:
\t\tif path.find(h) != -1:
\t\t\tif not _kr_hand.data.is_empty():
\t\t\t\treturn "hand"
\t\t\tbreak
\tvar is_sans := false
\tfor h in _SANS_HINTS:
\t\tif path.find(h) != -1:
\t\t\tis_sans = true
\t\t\tbreak
\tvar is_bold := false
\tfor h in _BOLD_HINTS:
\t\tif path.find(h) != -1:
\t\t\tis_bold = true
\t\t\tbreak
\tif is_sans:
\t\tif is_bold and not _kr_sans_bold.data.is_empty():
\t\t\treturn "sans_bold"
\t\treturn "sans"
\tif is_bold and not _kr_serif_bold.data.is_empty():
\t\treturn "serif_bold"
\treturn "serif"

func _get_base_fallback(key: String) -> FontFile:
\tmatch key:
\t\t"hand":
\t\t\treturn _kr_hand
\t\t"sans_bold":
\t\t\treturn _kr_sans_bold
\t\t"sans":
\t\t\treturn _kr_sans
\t\t"serif_bold":
\t\t\treturn _kr_serif_bold
\t\t_:
\t\t\treturn _kr_serif

func _read_u16_be(b: PackedByteArray, o: int) -> int:
\treturn (b[o] << 8) | b[o + 1]

func _read_i16_be(b: PackedByteArray, o: int) -> int:
\tvar v: int = (b[o] << 8) | b[o + 1]
\treturn v - 65536 if v >= 32768 else v

func _read_u32_be(b: PackedByteArray, o: int) -> int:
\treturn ((b[o] << 24) | (b[o + 1] << 16) | (b[o + 2] << 8) | b[o + 3]) & 0xFFFFFFFF

func _write_u16_be(b: PackedByteArray, o: int, v: int) -> void:
\tb[o] = (v >> 8) & 0xFF
\tb[o + 1] = v & 0xFF

func _write_i16_be(b: PackedByteArray, o: int, v: int) -> void:
\tvar u: int = v & 0xFFFF
\tb[o] = (u >> 8) & 0xFF
\tb[o + 1] = u & 0xFF

func _write_u32_be(b: PackedByteArray, o: int, v: int) -> void:
\tb[o] = (v >> 24) & 0xFF
\tb[o + 1] = (v >> 16) & 0xFF
\tb[o + 2] = (v >> 8) & 0xFF
\tb[o + 3] = v & 0xFF

func _calc_table_checksum(b: PackedByteArray, tofs: int, tlen: int) -> int:
\tvar s: int = 0
\tvar i: int = 0
\tvar end_i: int = (tlen + 3) & ~3
\tvar bsz: int = b.size()
\twhile i < end_i:
\t\tvar w0: int = b[tofs + i] if (tofs + i) < bsz else 0
\t\tvar w1: int = b[tofs + i + 1] if (tofs + i + 1) < bsz else 0
\t\tvar w2: int = b[tofs + i + 2] if (tofs + i + 2) < bsz else 0
\t\tvar w3: int = b[tofs + i + 3] if (tofs + i + 3) < bsz else 0
\t\ts = (s + ((w0 << 24) | (w1 << 16) | (w2 << 8) | w3)) & 0xFFFFFFFF
\t\ti += 4
\treturn s

func _make_metric_matched_fallback(key: String, p_asc: float, p_desc: float) -> FontFile:
\tvar base_ff: FontFile = _get_base_fallback(key)
\tvar base_bytes: PackedByteArray = base_ff.data
\tif base_bytes.size() < 12 or (p_asc <= 0.0 and p_desc <= 0.0):
\t\treturn base_ff
\tvar nt: int = _read_u16_be(base_bytes, 4)
\tvar head_ofs: int = -1
\tvar hhea_dir: int = -1
\tvar hhea_ofs: int = -1
\tvar hhea_len: int = 0
\tvar os2_dir: int = -1
\tvar os2_ofs: int = -1
\tvar os2_len: int = 0
\tfor i in range(nt):
\t\tvar o: int = 12 + i * 16
\t\tif o + 16 > base_bytes.size():
\t\t\tbreak
\t\tvar tag: String = base_bytes.slice(o, o + 4).get_string_from_ascii()
\t\tvar tofs: int = _read_u32_be(base_bytes, o + 8)
\t\tvar tlen: int = _read_u32_be(base_bytes, o + 12)
\t\tif tag == "head":
\t\t\thead_ofs = tofs
\t\telif tag == "hhea":
\t\t\thhea_dir = o
\t\t\thhea_ofs = tofs
\t\t\thhea_len = tlen
\t\telif tag == "OS/2":
\t\t\tos2_dir = o
\t\t\tos2_ofs = tofs
\t\t\tos2_len = tlen
\tif head_ofs < 0 or hhea_ofs < 0 or os2_ofs < 0:
\t\treturn base_ff
\tvar upm: int = _read_u16_be(base_bytes, head_ofs + 18)
\tvar cur_asc: int = _read_i16_be(base_bytes, hhea_ofs + 4)
\tvar cur_desc: int = -_read_i16_be(base_bytes, hhea_ofs + 6)
\tvar tgt_asc: int = clampi(maxi(cur_asc, int(ceil(p_asc * float(upm) / 1000.0))), cur_asc, 32000)
\tvar tgt_desc: int = clampi(maxi(cur_desc, int(ceil(p_desc * float(upm) / 1000.0))), cur_desc, 32000)
\tif tgt_asc == cur_asc and tgt_desc == cur_desc:
\t\treturn base_ff
\tvar ckey: String = "%s:%d:%d" % [key, tgt_asc, tgt_desc]
\tif _metric_cache.has(ckey):
\t\treturn _metric_cache[ckey]
\tvar b: PackedByteArray = base_bytes.duplicate()
\t_write_i16_be(b, hhea_ofs + 4, tgt_asc)
\t_write_i16_be(b, hhea_ofs + 6, -tgt_desc)
\t_write_i16_be(b, hhea_ofs + 8, 0)
\t_write_u32_be(b, hhea_dir + 4, _calc_table_checksum(b, hhea_ofs, hhea_len))
\t_write_i16_be(b, os2_ofs + 68, tgt_asc)
\t_write_i16_be(b, os2_ofs + 70, -tgt_desc)
\t_write_i16_be(b, os2_ofs + 72, 0)
\t_write_u16_be(b, os2_ofs + 74, tgt_asc)
\t_write_u16_be(b, os2_ofs + 76, tgt_desc)
\t_write_u32_be(b, os2_dir + 4, _calc_table_checksum(b, os2_ofs, os2_len))
\tvar ff := FontFile.new()
\tff.data = b
\t_metric_cache[ckey] = ff
\treturn ff

func _setup_korean_fonts():
\t_kr_serif = _load_ttf("res://Fonts/kr_serif_regular.ttf")
\t_kr_serif_bold = _load_ttf("res://Fonts/kr_serif_bold.ttf")
\t_kr_sans = _load_ttf("res://Fonts/kr_sans_regular.ttf")
\t_kr_sans_bold = _load_ttf("res://Fonts/kr_sans_bold.ttf")
\t_kr_hand = _load_ttf("res://Fonts/kr_hand_regular.ttf")
\tif _kr_serif.data.is_empty() and _kr_sans.data.is_empty():
\t\treturn
\t_sync_fallback_metrics()
\tvar def_theme := ThemeDB.get_default_theme()
\tif def_theme != null and def_theme.default_font is FontFile:
\t\tvar df: FontFile = def_theme.default_font
\t\tvar fb2: Array[Font] = []
\t\tfor existing in df.fallbacks:
\t\t\tfb2.append(existing)
\t\tfb2.append(_kr_sans)
\t\tdf.fallbacks = fb2

func _sync_fallback_metrics():
\tvar any_metric: bool = false
\t_patched_fonts.clear()
\tfor p in _ALL_FONT_PATHS:
\t\tvar f = ResourceLoader.load(p)
\t\tif f is FontFile:
\t\t\tvar orig_fb: Array[Font] = []
\t\t\tfor existing in f.fallbacks:
\t\t\t\tif existing != _kr_serif and existing != _kr_serif_bold and existing != _kr_sans and existing != _kr_sans_bold and existing != _kr_hand and not _metric_cache.values().has(existing):
\t\t\t\t\torig_fb.append(existing)
\t\t\t# Temporarily clear our fallback to query primary font's true native ascent/descent
\t\t\tf.fallbacks = orig_fb
\t\t\tvar p_asc: float = f.get_ascent(1000)
\t\t\tvar p_desc: float = f.get_descent(1000)
\t\t\tif p_asc > 0.0:
\t\t\t\tany_metric = true
\t\t\tvar key: String = _pick_fallback_key(p)
\t\t\tvar matched_fb: FontFile = _make_metric_matched_fallback(key, p_asc, p_desc)
\t\t\torig_fb.append(matched_fb)
\t\t\tf.fallbacks = orig_fb
\t\t\t_patched_fonts.append(f)
\t_metrics_synced = any_metric
'''


def generate_clue_rt_label_gd() -> str:
    """Safe extended ClueRTLabel.gd supporting {{display|TILE_NAME}} inline markup + BBCode-safe fallback.

    Fixes critical BBCode corruption bug where legacy offset-based erase/insert in
    darken_loaded_word() could slice through '[/color]' when called on already-darkened
    or repeated words (producing '[/colo[color=#7a1c25]]' and bleeding color to end of text).
    """
    return '''extends RichTextLabel

@export var pop_up_clue: Control
@onready var clue_board = %ClueBoard
var clue: Control

var opener_prefix: String = "[wave amp=6 freq=3][hint=]"
var start_color: String = "[color=#d49849]"
var replacement_color: String = "[color=#7a1c25]"
var closer: String = "[/url][/color][/hint][/wave]"

@export var make_ligher: bool = false
@export var make_darker: bool = false

const start_color_lighter: String = "[color=#f0ab51]"
const replacement_color_lighter: String = "[color=#a62633]"
const start_color_darker: String = "[color=#a17337]"
const replacement_color_darker: String = "[color=#5c151c]"

func _find_outside_bbcode(src: String, target: String) -> int:
\tvar tlen := target.length()
\tif tlen == 0:
\t\treturn -1
\tvar t_low := target.to_lower()
\tvar s_low := src.to_lower()
\tvar in_tag := false
\tvar i := 0
\tvar limit := src.length() - tlen
\twhile i <= limit:
\t\tvar ch := src[i]
\t\tif ch == "[":
\t\t\tin_tag = true
\t\t\ti += 1
\t\t\tcontinue
\t\tif ch == "]":
\t\t\tin_tag = false
\t\t\ti += 1
\t\t\tcontinue
\t\tif not in_tag and s_low.substr(i, tlen) == t_low:
\t\t\treturn i
\t\ti += 1
\treturn -1

func _ready():
\tadd_to_group("RTClues")
\tif make_ligher == true:
\t\tstart_color = start_color_lighter
\t\treplacement_color = replacement_color_lighter
\tif make_darker == true:
\t\tstart_color = start_color_darker
\t\treplacement_color = replacement_color_darker

\tmeta_underlined = false
\tif pop_up_clue == null:
\t\tprint("pop up needs to be assigned to RichTextLabel: ", self.text)
\telse:
\t\tclue = pop_up_clue.get_parent()

\tvar new_text: String = self.text
\tself.meta_clicked.connect(word_clicked)

\t# 1. Support explicit {{display|tile_name}} or {{tile_name}} markup for Korean inflections
\tvar used_markup := false
\tvar search_from := 0
\twhile true:
\t\tvar s_idx := new_text.find("{{", search_from)
\t\tif s_idx == -1:
\t\t\tbreak
\t\tvar e_idx := new_text.find("}}", s_idx + 2)
\t\tif e_idx == -1:
\t\t\tbreak
\t\tvar inner := new_text.substr(s_idx + 2, e_idx - (s_idx + 2))
\t\tvar display_txt := inner
\t\tvar meta_val := inner
\t\tvar pipe_idx := inner.find("|")
\t\tif pipe_idx != -1:
\t\t\tdisplay_txt = inner.substr(0, pipe_idx)
\t\t\tmeta_val = inner.substr(pipe_idx + 1)
\t\tvar rep := opener_prefix + start_color + "[url=" + meta_val.to_upper() + "]" + display_txt + closer
\t\tnew_text = new_text.substr(0, s_idx) + rep + new_text.substr(e_idx + 2)
\t\tsearch_from = s_idx + rep.length()
\t\tused_markup = true

\t# 2. Safe BBCode-aware fallback to reveal_words when markup is absent
\tif not used_markup and pop_up_clue != null:
\t\tvar clue_words: Array[String] = pop_up_clue.reveal_words
\t\tfor i in clue_words.size():
\t\t\tvar target_w := clue_words[i]
\t\t\tvar word_pos := _find_outside_bbcode(new_text, target_w)
\t\t\tif word_pos > -1:
\t\t\t\tvar matched := new_text.substr(word_pos, target_w.length())
\t\t\t\tvar rep := opener_prefix + start_color + "[url=" + target_w.to_upper() + "]" + matched + closer
\t\t\t\tnew_text = new_text.substr(0, word_pos) + rep + new_text.substr(word_pos + target_w.length())

\tself.text = new_text

func _darken_tag_idempotent(key: String, raw_val: String) -> void:
\tvar temp_text: String = self.text
\tvar pat_new: String = start_color + "[url=" + key + "]"
\tif temp_text.find(pat_new) != -1:
\t\ttemp_text = temp_text.replace(pat_new, replacement_color + "[url=" + key + "]")
\tvar pat_legacy: String = start_color + "[url]" + raw_val + "[/url]"
\tif temp_text.find(pat_legacy) != -1:
\t\ttemp_text = temp_text.replace(pat_legacy, replacement_color + "[url]" + raw_val + "[/url]")
\tif temp_text != self.text:
\t\tself.text = temp_text

func word_clicked(value):
\tvar key: String = str(value).to_upper()
\tclue_board.send_word_to_UI(key)
\tGlobalSfxPlayer.click_up.play()
\t_darken_tag_idempotent(key, str(value))

func darken_loaded_word(value):
\tvar key: String = str(value).to_upper()
\t_darken_tag_idempotent(key, str(value))
'''
