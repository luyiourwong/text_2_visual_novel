"""CG 匯出（docs/38 §4、docs/30 §12）：進入／換／離開 CG、場開頭 CG、CG 期間換表情、fade 還原、素材與缺圖。"""
from __future__ import annotations

import json

import pytest
from PIL import Image

from t2vn import cg_defs
from t2vn.export_renpy import ChapterInput, ExportError, export_book
from t2vn.placeholders import make_placeholders
from t2vn.renpy_preflight import check_project

from test_export_renpy import doc, make_env, render, scene  # 同資料夾（pytest 的 rootdir 匯入）

ELLIE = [{"char_id": "ellie", "expr": "neutral", "pos": "left"}]


def n(text, cg=None, para=1):
    line = {"type": "narration", "text": text, "source_para": para}
    if cg:
        line["cg"] = cg
    return line


def d(text, expr=None, cg=None, speaker="ellie"):
    line = {"type": "dialogue", "speaker": speaker, "text": text, "source_para": 1}
    if expr:
        line["expr"] = expr
    if cg:
        line["cg"] = cg
    return line


def body(lines, cast=ELLIE, **kw):
    out = render([ChapterInput("ch001", 1, "", doc(scene("ch001_sc01", cast=cast, lines=lines)))], **kw)
    text = out.files["vn_ch001.rpy"]
    return text.split("label ch001_sc01:\n", 1)[1], out


def test_enter_switch_and_leave_cg():
    text, out = body([n("a"), n("b", "cg_wave"), n("c", "cg_wave"), n("d", "cg_hug"), n("e")])
    assert text == (
        "    scene bg_scrapyard_dawn\n    with dissolve\n"
        '    show screen vn_caption("舊工坊・清晨")\n'
        "    show ellie neutral at left\n"
        '    "a"  # p1\n'
        "    scene cg_wave\n    with dissolve\n"
        '    "b"  # p1\n    "c"  # p1\n'
        "    scene cg_hug\n    with dissolve\n"
        '    "d"  # p1\n'
        "    scene bg_scrapyard_dawn\n    show ellie neutral at left\n    with dissolve\n"
        '    "e"  # p1\n'
        "    jump vn_end\n")
    assert [c["asset_id"] for c in out.manifest["cgs"]] == ["cg_wave", "cg_hug"]
    assert out.manifest["cgs"][0] == {"asset_id": "cg_wave", "file": "images/cg/cg_wave.png", "label": "cg_wave",
                                      "group": "cg_wave", "present": False}
    assert 'image cg_wave = "images/cg/cg_wave.png"' in out.files["vn_images.rpy"]


def test_scene_opening_with_cg_skips_background_and_sprites():
    text, _ = body([{"type": "direction", "effect": "shake"}, n("a", "cg_wave"), n("b")])
    head, rest = text.split('    "a"', 1)
    assert head.startswith("    scene cg_wave\n    with dissolve\n") and "show ellie" not in head and "bg_scrapyard" not in head
    assert "with vpunch" in head   # 演出照舊作用在 CG 上
    assert "    scene bg_scrapyard_dawn\n    show ellie neutral at left\n    with dissolve\n" in rest


def test_expression_change_during_cg_is_applied_on_leave():
    text, out = body([d("嗯", "neutral", "cg_wave"), d("糟了", "worried", "cg_wave"), d("好了")])
    cg_part, after = text.split("    scene bg_scrapyard_dawn\n", 1)
    assert "show ellie" not in cg_part
    assert after.startswith("    show ellie worried at left\n    with dissolve\n")
    assert any(s["char_id"] == "ellie" and s["expr"] == "worried" for s in out.manifest["sprites"])


def test_fade_restores_cg_then_next_line_decides():
    lines = [n("a", "cg_wave"), {"type": "direction", "effect": "fade_out"}, n("黑", "cg_wave"),
             {"type": "direction", "effect": "fade_in"}, n("b", "cg_wave"), n("c")]
    text, _ = body(lines)
    assert "    scene black\n    with fade\n" in text
    fade_in = text.split('    "黑"  # p1\n', 1)[1]
    assert fade_in.startswith("    scene cg_wave\n    with fade\n" + '    "b"  # p1\n')   # 還原成 CG，不多切一次
    assert fade_in.split('    "b"  # p1\n', 1)[1].startswith("    scene bg_scrapyard_dawn\n    show ellie neutral at left\n")


def test_fade_from_background_into_cg_line():
    lines = [n("a"), {"type": "direction", "effect": "fade_out"}, {"type": "direction", "effect": "fade_in"}, n("b", "cg_wave")]
    text, _ = body(lines)
    assert "    scene bg_scrapyard_dawn\n    show ellie neutral at left\n    with fade\n    scene cg_wave\n    with dissolve\n" in text


def test_scenes_do_not_carry_cg_over():
    chapter = doc(scene("ch001_sc01", lines=[n("a", "cg_wave")], next="ch001_sc02"),
                  scene("ch001_sc02", lines=[n("b")]))
    text = render([ChapterInput("ch001", 1, "", chapter)]).files["vn_ch001.rpy"]
    assert text.split("label ch001_sc02:\n", 1)[1].startswith("    scene bg_scrapyard_dawn\n")


def test_no_cg_output_is_unchanged():
    _text, out = body([n("a"), d("b", "smile")])
    assert out.manifest["cgs"] == [] and "cg_" not in out.files["vn_images.rpy"]


def test_bad_cg_id_is_an_error():
    with pytest.raises(ExportError, match="CG id"):
        body([n("a", "cg_Bad")])


# ------------------------------------------------------------------ export_book

def _with_cg(work, line_cg="cg_ch001_wave"):
    path = work / "scenes" / "ch001.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["scenes"][0]["lines"][0]["cg"] = line_cg
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def test_missing_cg_blocks_export_unless_placeholders(tmp_path):
    config, work, renpy = make_env(tmp_path)
    _with_cg(work)
    (work / "assets" / "bg").mkdir(parents=True)
    (work / "assets" / "bg" / "bg_scrapyard_dawn.png").write_bytes(b"png")
    with pytest.raises(ExportError, match="CG image.*cg_ch001_wave"):
        export_book(config, "bk", [1], renpy)
    assert not (renpy / "game" / "vn_ch001.rpy").exists()
    result = export_book(config, "bk", [1], renpy, placeholders=True)
    placeholder = renpy / "game" / "images" / "cg" / "cg_ch001_wave.png"
    with Image.open(placeholder) as image:
        assert image.size == (1920, 1080)
    assert "images/cg/cg_ch001_wave.png" in result.placeholders["created"]
    assert [i for i in check_project(renpy) if i["level"] == "error"] == []


def test_real_cg_is_copied_and_named_from_cg_json(tmp_path):
    config, work, renpy = make_env(tmp_path)
    _with_cg(work)
    for folder, name in (("bg", "bg_scrapyard_dawn"), ("cg", "cg_ch001_wave")):
        (work / "assets" / folder).mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (1920, 1080)).save(work / "assets" / folder / f"{name}.png")
    cg_defs.save_cg(config, work, {"schema_version": "0.1", "book_id": "bk", "cgs": {"cg_ch001_wave": {
        "names": {"zh-TW": "浪打上甲板"}, "chars": ["ellie"], "desc_en": "A wave."}}})
    result = export_book(config, "bk", [1], renpy)
    game = renpy / "game"
    assert (game / "images" / "cg" / "cg_ch001_wave.png").is_file() and "images/cg/cg_ch001_wave.png" in result.files
    manifest = json.loads((game / "vn_export.json").read_text(encoding="utf-8"))
    assert manifest["cgs"] == [{"asset_id": "cg_ch001_wave", "file": "images/cg/cg_ch001_wave.png", "label": "浪打上甲板",
                                "group": "cg_ch001_wave", "present": True}]
    assert "    scene cg_ch001_wave\n    with dissolve\n" in (game / "vn_ch001.rpy").read_text(encoding="utf-8")


def test_placeholders_never_overwrite_real_cg(tmp_path):
    game = tmp_path / "game"
    (game / "images" / "cg").mkdir(parents=True)
    Image.new("RGB", (10, 10), (255, 0, 0)).save(game / "images" / "cg" / "cg_a.png")
    report = make_placeholders({"backgrounds": [], "sprites": [], "cgs": [
        {"asset_id": "cg_a", "file": "images/cg/cg_a.png"}, {"asset_id": "cg_b", "file": "images/cg/cg_b.png"}]}, game)
    assert report == {"created": ["images/cg/cg_b.png"], "skipped": ["images/cg/cg_a.png"]}
    with Image.open(game / "images" / "cg" / "cg_a.png") as image:
        assert image.size == (10, 10)



# ------------------------------------------------------------------ 畫廊（docs/38 §9）

def test_gallery_lists_cgs_in_story_order_with_names_and_padding():
    _text, out = body([n("a", "cg_wave"), n("b", "cg_hug"), n("c", "cg_wave"), n("d")],
                      cg_names={"cg_wave": "浪[打]{甲板}", "cg_hug": '擁"抱'})
    gallery = out.files["vn_gallery.rpy"]
    assert out.manifest["gallery"] == {"file": "vn_gallery.rpy", "count": 2, "groups": 2}
    assert '    ("cg_wave", "浪[[打]{{甲板}"),\n    ("cg_hug", "擁\\"抱"),\n]' in gallery
    assert "        grid 3 1:\n" in gallery and gallery.count("            null\n") == 1  # 2 張補 1 格
    assert 'config.always_shown_screens.append("vn_gallery_entry")' in gallery
    assert "$ vn_seen = [c for c in vn_ids if renpy.seen_image(c)]" in gallery and 'use game_menu("CG 鑑賞", scroll="viewport"):' in gallery
    assert "screen vn_cg_view(cgs):" in gallery and 'key "game_menu" action Hide("vn_cg_view")' in gallery


def test_gallery_full_rows_have_no_padding():
    _text, out = body([n("a", "cg_a"), n("b", "cg_b"), n("c", "cg_c")])
    gallery = out.files["vn_gallery.rpy"]
    assert "        grid 3 1:\n" in gallery and "            null\n" not in gallery


def test_no_cg_means_no_gallery():
    _text, out = body([n("a"), d("b", "smile")])
    assert "vn_gallery.rpy" not in out.files and out.manifest["gallery"] is None


def test_export_removes_stale_gallery_when_cgs_are_gone(tmp_path):
    config, work, renpy = make_env(tmp_path)
    _with_cg(work)
    (work / "assets" / "bg").mkdir(parents=True)
    (work / "assets" / "bg" / "bg_scrapyard_dawn.png").write_bytes(b"png")
    export_book(config, "bk", [1], renpy, placeholders=True)
    game = renpy / "game"
    assert (game / "vn_gallery.rpy").is_file()
    path = work / "scenes" / "ch001.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    del data["scenes"][0]["lines"][0]["cg"]
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    result = export_book(config, "bk", [1], renpy, placeholders=True)
    assert not (game / "vn_gallery.rpy").exists() and any("vn_gallery.rpy removed" in w for w in result.warnings)
    assert [i for i in check_project(renpy) if i["level"] == "error"] == []


# ------------------------------------------------------------------ 差分（docs/38 §10）

def test_variants_share_one_gallery_cell_base_first():
    groups = {"cg_arm_shen": "cg_arm", "cg_arm_zhang": "cg_arm"}
    names = {"cg_arm": "掰手腕", "cg_arm_shen": "掰手腕（差分）", "cg_arm_zhang": "老張"}
    _text, out = body([n("a", "cg_arm_shen"), n("b", "cg_wave"), n("c", "cg_arm"), n("d", "cg_arm_zhang")],
                      cg_names=names, cg_groups=groups)
    gallery = out.files["vn_gallery.rpy"]
    assert out.manifest["gallery"] == {"file": "vn_gallery.rpy", "count": 4, "groups": 2}
    assert [c["group"] for c in out.manifest["cgs"]] == ["cg_arm", "cg_wave", "cg_arm", "cg_arm"]
    assert ('define vn_gallery_groups = [\n'
            '    ("掰手腕", ["cg_arm", "cg_arm_shen", "cg_arm_zhang"]),\n'
            '    ("cg_wave", ["cg_wave"]),\n]') in gallery
    flat = gallery.split("define vn_gallery_cgs = [\n", 1)[1].split("]\n", 1)[0]
    assert flat.count("\n") == 4   # vn_gallery_cgs 仍是每張一列（計數與驗收用）
    assert "        grid 3 1:\n" in gallery and gallery.count("            null\n") == 1
    assert 'action Show("vn_cg_view", cgs=vn_seen)' in gallery and "SetScreenVariable(\"vn_i\", vn_i + 1)" in gallery


def test_variant_group_named_after_unused_base():
    _text, out = body([n("a", "cg_arm_shen")], cg_names={"cg_arm": "掰手腕", "cg_arm_shen": "掰手腕（差分）"},
                      cg_groups={"cg_arm_shen": "cg_arm"})
    assert '    ("掰手腕", ["cg_arm_shen"]),' in out.files["vn_gallery.rpy"]


def test_export_book_groups_variants_from_cg_json(tmp_path):
    config, work, renpy = make_env(tmp_path)
    path = work / "scenes" / "ch001.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    lines = data["scenes"][0]["lines"]
    lines[0]["cg"] = "cg_arm"
    lines[1]["cg"] = "cg_arm_shen"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    (work / "assets" / "bg").mkdir(parents=True)
    (work / "assets" / "bg" / "bg_scrapyard_dawn.png").write_bytes(b"png")
    cg_defs.save_cg(config, work, {"schema_version": "0.1", "book_id": "bk", "cgs": {
        "cg_arm": {"names": {"zh-TW": "掰手腕"}, "chars": ["ellie"], "desc_en": "Arm wrestling."},
        "cg_arm_shen": {"variant_of": "cg_arm", "chars": ["lao_zhang"]}}})
    result = export_book(config, "bk", [1], renpy, placeholders=True)
    assert [(c["asset_id"], c["label"], c["group"]) for c in result.manifest["cgs"]] == [
        ("cg_arm", "掰手腕", "cg_arm"), ("cg_arm_shen", "掰手腕（差分）", "cg_arm")]
    gallery = (renpy / "game" / "vn_gallery.rpy").read_text(encoding="utf-8")
    assert '    ("掰手腕", ["cg_arm", "cg_arm_shen"]),' in gallery
    assert [i for i in check_project(renpy) if i["level"] == "error"] == []

