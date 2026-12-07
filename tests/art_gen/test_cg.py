"""CG 第 2 階段（docs/38 §2–§3）：art/cg.json 讀寫、manifest 掃描、提示詞、出圖、挑圖、asset_profiles.cg。"""
from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from PIL import Image

from t2vn import art_prompts, art_studio, cg_defs
from t2vn.art_gen import generate, list_candidates, refresh_manifest, select_candidate
from t2vn.asset_manifest import collect_needs
from t2vn.config import parse_config

CAST = {"book_id": "bk", "characters": {"ellie": {"names": {"zh-TW": "艾莉"}}, "zhang": {"names": {"zh-TW": "老張"}}}}
SCENES = {"scenes": [
    {"scene_id": "ch001_sc01", "location_id": "yard", "time_of_day": "dawn", "bg": {"asset_id": "bg_yard_dawn"},
     "cast": [{"char_id": "ellie", "expr": "neutral", "pos": "center"}],
     "lines": [{"type": "narration", "text": "a", "source_para": 1},
               {"type": "narration", "text": "b", "source_para": 2, "cg": "cg_ch001_wave"},
               {"type": "dialogue", "speaker": "ellie", "text": "c", "source_para": 3, "cg": "cg_ch001_wave"},
               {"type": "direction", "effect": "shake"}]},
    {"scene_id": "ch001_sc02", "location_id": "deck", "time_of_day": "night", "bg": {"asset_id": "bg_deck_night"},
     "lines": [{"type": "narration", "text": "d", "source_para": 4, "cg": "cg_ch001_wave"},
               {"type": "narration", "text": "e", "source_para": 5, "cg": "cg_ch001_hug"}]},
]}
CG_DOC = {"schema_version": "0.1", "book_id": "bk", "cgs": {
    "cg_ch001_wave": {"names": {"zh-TW": "浪打上甲板"}, "chars": ["ellie"], "location_id": "deck", "time_of_day": "night",
                      "tags": "1girl, wet, dynamic angle", "desc_en": "A girl clings to a rope as a wave hits the deck"},
    "cg_ch001_hug": {"names": {"zh-TW": "擁抱"}, "chars": ["ellie", "zhang"], "tags": "hug", "desc_en": "Two people hug."},
}}
ART = {"characters": {"ellie": {"tags": "short hair, goggles"}, "zhang": {"tags": "old man, beard"}},
       "locations": {"deck": {"tags": "ship deck, railing"}}, "cg": {"extra": "cinematic lighting"}}
PROFILES = {
    "opaque": {"kind": "anima", "models": {"unet": "opaque-unet.safetensors", "clip": "c.safetensors", "vae": "v.safetensors"}},
    "wide": {"kind": "anima", "models": {"unet": "wide-unet.safetensors", "clip": "c.safetensors", "vae": "v.safetensors"}},
}


def _png(size, color=(30, 60, 90)):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()


class Fake:
    def __init__(self):
        self.calls = []

    def models(self):
        return {"unet": ["anima-preview.safetensors"], "clip": ["qwen_3_06b_base.safetensors"],
                "vae": ["qwen_image_vae.safetensors"], "lora": []}

    def prepare(self, profile, positive, negative, seed, width, height):
        self.calls.append({"profile": profile, "positive": positive, "negative": negative, "size": (width, height)})
        return {"size": (width, height)}

    def run(self, job, should_stop):
        return [_png(job["size"])]


def _config(tmp_path: Path, **comfy):
    library = tmp_path / "library"
    (library / "b").mkdir(parents=True, exist_ok=True)
    return parse_config({"project_root": str(tmp_path / "project"),
                         "book_library": {"path": str(library), "access": "read_only"},
                         "comfyui": {"base_url": "http://127.0.0.1:8188", "profiles": PROFILES, **comfy}})


@pytest.fixture
def env(tmp_path):
    config = _config(tmp_path, default_profile="opaque", asset_profiles={"cg": "wide"})
    work = tmp_path / "project" / "works" / "bk"
    (work / "scenes").mkdir(parents=True)
    (work / "art").mkdir()
    (work / "scenes" / "ch001.json").write_text(json.dumps(SCENES, ensure_ascii=False), encoding="utf-8")
    (work / "cast.json").write_text(json.dumps(CAST, ensure_ascii=False), encoding="utf-8")
    (work / "art" / "style.json").write_text(json.dumps(ART), encoding="utf-8")
    cg_defs.save_cg(config, work, json.loads(json.dumps(CG_DOC)))
    refresh_manifest(config, work, "bk")
    return config, work


def _manifest(work):
    return json.loads((work / "manifest.json").read_text(encoding="utf-8"))


# ------------------------------------------------------------------ cg.json

def test_load_missing_is_empty(tmp_path):
    assert cg_defs.load_cg(tmp_path / "bk", "bk") == {"schema_version": "0.1", "book_id": "bk", "cgs": {}}


def test_save_validates_and_backs_up(env):
    config, work = env
    bad = json.loads(json.dumps(CG_DOC))
    bad["cgs"]["cg_ch001_wave"]["chars"] = ["player"]
    with pytest.raises(cg_defs.CgError):
        cg_defs.save_cg(config, work, bad)
    doc = cg_defs.load_cg(work)
    doc["cgs"]["cg_ch001_wave"]["notes"] = "改過"
    cg_defs.save_cg(config, work, doc)
    assert list((work / "art" / "_history").glob("cg_*.json"))
    assert cg_defs.definitions(work)["cg_ch001_wave"]["notes"] == "改過"


def test_load_rejects_broken_file(tmp_path):
    work = tmp_path / "bk"
    (work / "art").mkdir(parents=True)
    (work / "art" / "cg.json").write_text('{"schema_version": "0.1", "book_id": "bk", "cgs": {"bad": {}}}', encoding="utf-8")
    with pytest.raises(cg_defs.CgError, match="格式不對"):
        cg_defs.load_cg(work)


def test_cg_refs_order_and_dedupe():
    assert cg_defs.cg_refs([SCENES]) == {"cg_ch001_wave": ["ch001_sc01", "ch001_sc02"], "cg_ch001_hug": ["ch001_sc02"]}


# ------------------------------------------------------------------ manifest

def test_manifest_lists_cg_with_names_and_scenes(env):
    _config_, work = env
    cgs = {a["asset_id"]: a for a in _manifest(work)["assets"] if a["kind"] == "cg"}
    assert set(cgs) == {"cg_ch001_wave", "cg_ch001_hug"}
    wave = cgs["cg_ch001_wave"]
    assert wave["file"] == "assets/cg/cg_ch001_wave.png" and wave["names"] == {"zh-TW": "浪打上甲板"}
    assert wave["used_in"] == ["ch001_sc01", "ch001_sc02"]
    assert wave["spec"] == {"width": 1920, "height": 1080, "format": "png"}


def test_manifest_without_definition_uses_id():
    needs = collect_needs([SCENES], CAST, None, "zh-TW")
    assert {n["asset_id"]: n["names"]["zh-TW"] for n in needs if n["kind"] == "cg"} == {
        "cg_ch001_wave": "cg_ch001_wave", "cg_ch001_hug": "cg_ch001_hug"}


def test_assets_page_orders_bg_then_cg(env):
    _config_, work = env
    kinds = [a["kind"] for a in art_studio.list_assets(work)["assets"]]
    rank = {"bg": 0, "cg": 1, "headshot": 2, "sprite": 2}
    assert [rank[k] for k in kinds] == sorted(rank[k] for k in kinds) and kinds.count("cg") == 2


# ------------------------------------------------------------------ 提示詞

def test_cg_prompt_order_and_description():
    prompt = art_prompts.cg_prompt("cg_ch001_wave", CG_DOC["cgs"]["cg_ch001_wave"], ART)
    tagline, sentence = prompt["positive"].split("\n")
    assert tagline.index("1girl") < tagline.index("short hair") < tagline.index("ship deck") < tagline.index("night") \
        < tagline.index("cinematic lighting")
    assert "simple background" not in tagline and "no humans" not in tagline and "solo" not in tagline
    assert sentence == "A girl clings to a rope as a wave hits the deck."
    assert "speech bubble" in prompt["negative"] and (prompt["width"], prompt["height"]) == (1280, 720)
    assert prompt["warnings"] == []


def test_cg_prompt_warns_missing_count_tag_and_character():
    art = {"characters": {"ellie": {"tags": "short hair"}}}
    warnings = art_prompts.cg_prompt("cg_ch001_hug", CG_DOC["cgs"]["cg_ch001_hug"], art)["warnings"]
    assert any("人數標籤" in w for w in warnings) and any("zhang" in w for w in warnings)
    ok = dict(CG_DOC["cgs"]["cg_ch001_hug"], tags="1girl, 1boy, hug")
    assert not any("人數標籤" in w for w in art_prompts.cg_prompt("cg_x", ok, art)["warnings"])


@pytest.mark.parametrize("cg_def, match", [(None, "沒有 CG 設定"), ({"chars": [], "desc_en": " "}, "desc_en"),
                                           ({"chars": [], "desc_en": "x", "time_of_day": "noon"}, "time_of_day")])
def test_cg_prompt_errors(cg_def, match):
    with pytest.raises(ValueError, match=match):
        art_prompts.cg_prompt("cg_x", cg_def, ART)


def test_style_cg_section_merges():
    merged = art_prompts.merge_art({"cg": {"width": 1344}})
    assert merged["cg"] == {"width": 1344, "height": 720, "extra": "", "max_per_chapter": 2}


# ------------------------------------------------------------------ 出圖與挑圖

def test_generate_uses_cg_profile_and_prompt(env):
    config, work = env
    fake = Fake()
    report = generate(config, work, fake, candidates=1, only=["cg_ch001_wave", "bg_yard_dawn"])
    assert sorted(report.generated) == ["bg_yard_dawn", "cg_ch001_wave"] and not report.failed
    by_prompt = {("cg" if "goggles" in c["positive"] else "bg"): c for c in fake.calls}
    assert by_prompt["cg"]["profile"]["unet"] == "wide-unet.safetensors"
    assert by_prompt["bg"]["profile"]["unet"] == "opaque-unet.safetensors"
    meta = list_candidates(work, "cg_ch001_wave")[0]["meta"]
    assert meta["profile"] == "wide" and meta["positive"].endswith("hits the deck.")
    assert {a["asset_id"]: a["status"] for a in _manifest(work)["assets"]}["cg_ch001_wave"] == "generated"


def test_generate_fails_only_undefined_cg(env):
    config, work = env
    doc = cg_defs.load_cg(work)
    del doc["cgs"]["cg_ch001_hug"]
    cg_defs.save_cg(config, work, doc)
    report = generate(config, work, Fake(), candidates=1, only=["cg_ch001_hug", "cg_ch001_wave"])
    assert "沒有 CG 設定" in report.failed["cg_ch001_hug"] and report.generated == ["cg_ch001_wave"]


def test_select_cg_crops_to_1920x1080_rgb(env):
    config, work = env
    generate(config, work, Fake(), candidates=1, only=["cg_ch001_wave"])
    name = list_candidates(work, "cg_ch001_wave")[0]["name"]
    asset = select_candidate(config, work, "cg_ch001_wave", name)
    assert asset["status"] == "processed"
    with Image.open(work / "assets" / "cg" / "cg_ch001_wave.png") as image:
        assert image.size == (1920, 1080) and image.mode == "RGB"


def test_config_accepts_cg_asset_profile(tmp_path):
    assert _config(tmp_path, asset_profiles={"cg": "wide"}).comfy_asset_profiles == {"cg": "wide"}
