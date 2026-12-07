"""依素材類型指定 profile、transparent profile、候選圖記錄實際設定（docs/31 §4.2，2026-12-06）。"""
from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
import yaml
from PIL import Image, ImageDraw

from t2vn import art_gen, art_prompts
from t2vn.art_gen import generate, list_candidates, refresh_manifest, select_candidate
from t2vn.config import ConfigError, parse_config
from t2vn.settings import apply_settings, read_settings

CAST = {"book_id": "bk", "characters": {"ellie": {"names": {"zh-TW": "艾莉"}}}}
SCENES = {"scenes": [{"scene_id": "ch001_sc01", "location_id": "yard", "time_of_day": "dawn", "bg": {"asset_id": "bg_yard_dawn"},
                      "cast": [{"char_id": "ellie", "expr": "neutral", "pos": "center"}], "bgm": "bgm_a",
                      "lines": [{"type": "narration", "text": "x", "source_para": 1}]}]}

PROFILES = {
    "opaque": {"kind": "anima", "workflow": "opaque.json",
               "models": {"unet": "opaque-unet.safetensors", "clip": "c.safetensors", "vae": "v.safetensors"},
               "presets": {"turbo": {"steps": 4, "cfg": 1, "lora": "turbo.safetensors", "lora_strength": 1}},
               "default_preset": "turbo"},
    "clear": {"kind": "anima", "workflow": "transparent.json", "transparent": True,
              "models": {"unet": "clear-unet.safetensors", "clip": "c.safetensors", "vae": "v.safetensors"}},
}


def _rgba_png(size, transparent):
    """transparent=True：透明底＋不透明人形；False：綠底＋人形（舊流程的候選圖）。"""
    image = Image.new("RGBA", size, (0, 0, 0, 0) if transparent else (0, 200, 0, 255))
    ImageDraw.Draw(image).rectangle([size[0] // 4, size[1] // 5, size[0] * 3 // 4, size[1] - 2], fill=(190, 40, 40, 255))
    buf = io.BytesIO()
    image.save(buf, "PNG")
    return buf.getvalue()


class Fake:
    def __init__(self):
        self.calls = []

    def models(self):
        return {"unet": ["anima-preview.safetensors"], "clip": ["qwen_3_06b_base.safetensors"], "vae": ["qwen_image_vae.safetensors"], "lora": []}

    def prepare(self, profile, positive, negative, seed, width, height):
        self.calls.append({"profile": profile, "positive": positive})
        return {"size": (width, height), "transparent": bool(profile.get("transparent"))}

    def run(self, job, should_stop):
        return [_rgba_png(job["size"], job["transparent"])]


def _raw(tmp_path: Path, **comfy) -> dict:
    library = tmp_path / "library"
    (library / "b").mkdir(parents=True, exist_ok=True)
    return {"project_root": str(tmp_path / "project"), "book_library": {"path": str(library), "access": "read_only"},
            "books": [{"book_id": "bk", "source_dir": "b", "lang": "zh-TW", "display_name": {"zh-TW": "書"}}],
            "comfyui": {"base_url": "http://127.0.0.1:8188", "profiles": PROFILES, **comfy}}


@pytest.fixture
def env(tmp_path):
    work = tmp_path / "project" / "works" / "bk"
    (work / "scenes").mkdir(parents=True)
    (work / "scenes" / "ch001.json").write_text(json.dumps(SCENES, ensure_ascii=False), encoding="utf-8")
    (work / "cast.json").write_text(json.dumps(CAST, ensure_ascii=False), encoding="utf-8")
    config = parse_config(_raw(tmp_path, default_profile="opaque", asset_profiles={"sprite": "clear"}))
    refresh_manifest(config, work, "bk")
    return config, work


# ------------------------------------------------------------------ 設定

def test_config_parses_asset_profiles_and_transparent(tmp_path):
    config = parse_config(_raw(tmp_path, default_profile="opaque", asset_profiles={"sprite": "clear", "bg": ""}))
    assert config.comfy_asset_profiles == {"sprite": "clear"}   # 空字串＝不指定
    assert config.comfy_profiles["clear"]["transparent"] is True
    assert config.comfy_profiles["opaque"]["transparent"] is False   # 沒寫＝false


@pytest.mark.parametrize("bad", [{"cover": "clear"}, {"sprite": "nope"}, ["sprite"], {"sprite": 3}])
def test_config_rejects_bad_asset_profiles(tmp_path, bad):
    with pytest.raises(ConfigError):
        parse_config(_raw(tmp_path, asset_profiles=bad))


def test_config_rejects_non_bool_transparent(tmp_path):
    raw = _raw(tmp_path)
    raw["comfyui"]["profiles"] = {"clear": {**PROFILES["clear"], "transparent": "yes"}}
    with pytest.raises(ConfigError, match="transparent"):
        parse_config(raw)


def test_settings_round_trip_and_cleanup_when_profile_removed(tmp_path):
    (tmp_path / "project").mkdir()
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(_raw(tmp_path), allow_unicode=True), encoding="utf-8")
    cfg = apply_settings(path, {"comfyui": {"asset_profiles": {"sprite": "clear", "headshot": ""}}})
    assert cfg.comfy_asset_profiles == {"sprite": "clear"}
    assert read_settings(cfg, path)["comfyui"]["asset_profiles"] == {"sprite": "clear"}
    # 刪掉被指定的 profile：asset_profiles 跟著清掉，不會讓設定檔變成讀不回來
    cfg = apply_settings(path, {"comfyui": {"remove_profiles": ["clear"]}})
    assert cfg.comfy_asset_profiles == {} and "asset_profiles" not in yaml.safe_load(path.read_text(encoding="utf-8"))["comfyui"]


# ------------------------------------------------------------------ 決定用哪一組

def test_asset_profile_overrides_book_and_default(env):
    config, _work = env
    art = {"comfy": {"profile": "opaque"}}
    assert art_gen.resolve_profile(Fake(), art, config, "sprite")["profile"] == "clear"
    assert art_gen.resolve_profile(Fake(), art, config, "bg")["profile"] == "opaque"
    assert art_gen.resolve_profile(Fake(), {}, config, "headshot")["profile"] == "opaque"   # 沒指定的類型照舊跟預設
    info = art_gen.describe_profile({}, config, "sprite")
    assert info["via"] == "asset" and info["transparent"] is True and info["workflow"] == "transparent.json"
    assert art_gen.describe_profile({}, config)["via"] == "default"


def test_sprite_prompt_background_follows_transparent():
    opaque = art_prompts.sprite_prompt("ellie", "neutral", {})["positive"]
    clear = art_prompts.sprite_prompt("ellie", "neutral", {}, transparent=True)["positive"]
    assert "green background" in opaque and "white background" not in opaque
    assert "white background" in clear and "green background" not in clear


# ------------------------------------------------------------------ 出圖與挑圖

def test_generate_uses_profile_per_kind_and_records_it(env):
    config, work = env
    backend = Fake()
    report = generate(config, work, backend, candidates=1)
    assert report.generated == ["bg_yard_dawn", "sprite_ellie_neutral"]
    by_kind = {("sprite" if "solo" in c["positive"] else "bg"): c for c in backend.calls}
    assert by_kind["bg"]["profile"]["profile"] == "opaque" and "green background" not in by_kind["bg"]["positive"]
    assert by_kind["sprite"]["profile"]["profile"] == "clear" and "white background" in by_kind["sprite"]["positive"]

    bg_meta = list_candidates(work, "bg_yard_dawn")[0]["meta"]
    assert bg_meta["profile"] == "opaque" and bg_meta["workflow"] == "opaque.json" and bg_meta["preset"] == "turbo"
    assert bg_meta["loras"] == ["turbo.safetensors"] and bg_meta["transparent"] is False
    assert bg_meta["model"] == "opaque-unet.safetensors"
    sp_meta = list_candidates(work, "sprite_ellie_neutral")[0]["meta"]
    assert sp_meta["profile"] == "clear" and sp_meta["transparent"] is True and sp_meta["model"] == "clear-unet.safetensors"


def test_candidate_meta_marks_builtin_workflow_without_profile(tmp_path):
    work = tmp_path / "project" / "works" / "bk"
    (work / "scenes").mkdir(parents=True)
    (work / "scenes" / "ch001.json").write_text(json.dumps(SCENES, ensure_ascii=False), encoding="utf-8")
    (work / "cast.json").write_text(json.dumps(CAST, ensure_ascii=False), encoding="utf-8")
    raw = _raw(tmp_path)
    raw["comfyui"].pop("profiles")
    config = parse_config(raw)
    refresh_manifest(config, work, "bk")
    generate(config, work, Fake(), candidates=1, only=["bg_yard_dawn"])
    meta = list_candidates(work, "bg_yard_dawn")[0]["meta"]
    assert meta["profile"] == "" and meta["workflow"] == "builtin:anima" and meta["preset"] == "" and meta["loras"] == []


def test_select_keeps_alpha_of_transparent_sprite(env):
    config, work = env
    generate(config, work, Fake(), candidates=1)
    name = list_candidates(work, "sprite_ellie_neutral")[0]["name"]
    select_candidate(config, work, "sprite_ellie_neutral", name)
    sprite = Image.open(work / "assets/sprite/ellie_neutral.png")
    assert sprite.size == (800, 1600) and sprite.mode == "RGBA"
    assert sprite.getpixel((2, 2))[3] == 0 and sprite.getpixel((400, 1590))[3] == 255
    assert sprite.getpixel((400, 1590))[:3] == (190, 40, 40)   # 沒被去溢色改色


def test_select_still_chroma_keys_old_green_candidates(env):
    config, work = env
    folder = work / "assets/_candidates/sprite_ellie_neutral"
    folder.mkdir(parents=True)
    (folder / "7.png").write_bytes(_rgba_png((672, 1568), transparent=False))
    select_candidate(config, work, "sprite_ellie_neutral", "7.png")
    sprite = Image.open(work / "assets/sprite/ellie_neutral.png")
    assert sprite.getpixel((2, 2))[3] == 0 and sprite.getpixel((400, 1590))[3] == 255


def test_select_flattens_transparent_background_candidate(env):
    config, work = env
    folder = work / "assets/_candidates/bg_yard_dawn"
    folder.mkdir(parents=True)
    (folder / "1.png").write_bytes(_rgba_png((1344, 768), transparent=True))
    select_candidate(config, work, "bg_yard_dawn", "1.png")
    assert Image.open(work / "assets/bg/bg_yard_dawn.png").mode == "RGB"   # 背景一律不透明


def test_cutout_alpha_mode_reports_no_background_color():
    from t2vn.sprite_cutout import cutout

    image = Image.open(io.BytesIO(_rgba_png((400, 800), transparent=True)))
    out, report = cutout(image, mode="alpha")
    assert report["mode"] == "alpha" and report["background"] is None and out.size == (800, 1600)
    assert 0 < report["removed_ratio"] < 1
