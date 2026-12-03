"""出圖分頁接 t2c 1.23.0–1.25.0（P2 提示詞區塊、P3 提示詞格式、P4 沒有卡片的角色也能選圖）。

- /panels 每格多 explore、unresolved、stale、stale_reasons、prompt_edit
- /panel_prompt 讀寫這一格的提示詞（分鏡那一格的 prompt 欄位），依 profile 顯示 MOSS 的 JSON 或 Anima 的標籤＋句子
- config.yaml 的 comfyui.profiles 收 prompt_format、anima_tags，comic_cfg() 疊到 t2c 的設定
- /pages 列出探索用的格；組版時提醒，不阻擋

P4 的部分要 vendored t2c 1.25.0（`stale.explore_panels`）；還沒同步時那幾項跳過。
"""
import json

import pytest

from t2vn import comic
from t2vn.config import ConfigError, parse_config
from tests.studio.test_comic_pipeline import FIX, fake_comfy, pipeline, render_project  # noqa: F401

PANEL = "p001_k3"           # 範例裡只有 hao 的那一格


def _has_p4():
    from vendor.t2c import stale

    return hasattr(stale, "explore_panels")


needs_p4 = pytest.mark.skipif(not _has_p4(), reason="vendored t2c 還沒同步到 1.25.0（tools/sync_t2c.py）")


def add_nobody(root):
    """把一個還沒有卡片的角色 nobody 加進 PANEL（探索用）。"""
    path = root / "storyboard" / "ch001.json"
    board = json.loads(path.read_text(encoding="utf-8"))
    panel = next(p for pg in board["pages"] for p in pg["panels"] if p["id"] == PANEL)
    panel["characters"].append({"id": "nobody", "box": [0.55, 0.1, 0.95, 0.95]})
    path.write_text(json.dumps(board, ensure_ascii=False), encoding="utf-8")


def add_card(root, cid="nobody"):
    text = (root / "bible" / "characters" / "hao.md").read_text(encoding="utf-8")
    text = text.replace("id: hao", "id: %s" % cid).replace("name: 周子浩", "name: 無名").replace("aliases: [阿浩]", "aliases: []")
    (root / "bible" / "characters" / ("%s.md" % cid)).write_text(text, encoding="utf-8")


def rows_of(data):
    return {row["id"]: row for row in data["panels"]}


# ---- /panels 的欄位 ---------------------------------------------------------------------

def test_panels_carry_explore_stale_and_prompt_edit(pipeline, monkeypatch):
    config, root, replies = pipeline
    render_project(config, root, replies, candidates=1)
    add_nobody(root)
    fake_comfy(monkeypatch)
    comic.render_chapter("demo", "ch001", 1, config=config)
    rows = rows_of(comic.panels("demo", "ch001", 1, config))
    for row in rows.values():
        assert isinstance(row["explore"], list) and isinstance(row["stale"], bool)
        assert row["stale_reasons"] == [] and row["prompt_edit"] == []
    assert rows[PANEL]["explore"] == ["nobody"] and rows[PANEL]["unresolved"][0]["id"] == "nobody"

    comic.save_panel_prompt("demo", "ch001", 1, "p001_k1", {"add": "rain"}, config=config)
    rows = rows_of(comic.panels("demo", "ch001", 1, config))
    assert rows["p001_k1"]["prompt_edit"] == ["add"]
    assert rows["p001_k1"]["stale"] is True
    assert "這一格的提示詞手動改了" in rows["p001_k1"]["stale_reasons"]


def test_explore_panel_can_be_picked(pipeline, monkeypatch):
    """t2vn 的出圖分頁本來就沒有擋探索用的選圖；這裡確認選得下去（P4 之前 t2c 的介面是擋的）。"""
    config, root, replies = pipeline
    render_project(config, root, replies, candidates=1)
    add_nobody(root)
    fake_comfy(monkeypatch)
    comic.render_chapter("demo", "ch001", 1, config=config)
    image = rows_of(comic.panels("demo", "ch001", 1, config))[PANEL]["candidates"][0]["file"]
    entry = comic.pick("demo", "ch001", 1, PANEL, image, config=config)
    assert entry["image"] == image


@needs_p4
def test_adding_the_card_marks_the_picked_panel_stale(pipeline, monkeypatch):
    config, root, replies = pipeline
    render_project(config, root, replies, candidates=1)
    add_nobody(root)
    fake_comfy(monkeypatch)
    comic.render_chapter("demo", "ch001", 1, config=config)
    image = rows_of(comic.panels("demo", "ch001", 1, config))[PANEL]["candidates"][0]["file"]
    assert comic.pick("demo", "ch001", 1, PANEL, image, config=config)["explore"] == ["nobody"]
    assert rows_of(comic.panels("demo", "ch001", 1, config))[PANEL]["stale"] is False
    add_card(root)
    row = rows_of(comic.panels("demo", "ch001", 1, config))[PANEL]
    assert row["explore"] == [] and row["stale"] is True
    assert row["stale_reasons"][0].startswith("角色「nobody」補上卡片了")


# ---- /panel_prompt ------------------------------------------------------------------------

def test_panel_prompt_moss_shows_json_and_saves_edits(pipeline):
    config, root, replies = pipeline
    render_project(config, root, replies, candidates=1)
    info = comic.panel_prompt("demo", "ch001", 1, "p001_k1", profile="moss", config=config)
    assert info["format"] == "moss" and info["kind"] == "moss"
    assert info["positive"] == info["auto_positive"] and json.loads(info["positive"])["items"]
    assert info["edit"] == {"add": "", "negative_add": "", "replace": "", "negative_replace": ""}

    saved = comic.save_panel_prompt("demo", "ch001", 1, "p001_k1", {"add": "rain", "negative_add": "blurry"},
                                    profile="moss", config=config)
    assert json.loads(saved["positive"])["summary"]["caption"].endswith("Rain.")
    assert saved["negative"].endswith("blurry") and saved["auto_negative"] == info["auto_negative"]
    board = json.loads((root / "storyboard" / "ch001.json").read_text(encoding="utf-8"))
    assert board["pages"][0]["panels"][0]["prompt"] == {"add": "rain", "negative_add": "blurry"}

    replaced = comic.save_panel_prompt("demo", "ch001", 1, "p001_k1", {"replace": "not json"}, profile="moss", config=config)
    assert replaced["positive"] == "not json"
    assert any("不是 JSON" in w for w in replaced["warnings"]) and any("不會跟著視覺聖經" in w for w in replaced["warnings"])

    cleared = comic.save_panel_prompt("demo", "ch001", 1, "p001_k1", {}, profile="moss", config=config)
    assert cleared["positive"] == cleared["auto_positive"]
    board = json.loads((root / "storyboard" / "ch001.json").read_text(encoding="utf-8"))
    assert "prompt" not in board["pages"][0]["panels"][0]


def test_panel_prompt_anima_shows_tags_and_sentences(pipeline):
    config, root, replies = pipeline
    render_project(config, root, replies, candidates=1)
    info = comic.panel_prompt("demo", "ch001", 1, "p001_k5", profile="anima", config=config)
    assert info["format"] == "anima"
    assert info["positive"].startswith("masterpiece, best quality")
    assert "1girl" in info["positive"] and "1boy" in info["positive"]
    with pytest.raises(ValueError):
        json.loads(info["positive"])


@pytest.mark.parametrize("panel, edit, message", [
    ("", {}, "要指定格"),
    ("p001_k1", "x", "edit 要是物件"),
    ("p001_k1", {"bogus": "x"}, "bogus"),
    ("p099_k9", {}, "p099_k9"),
])
def test_panel_prompt_rejects_bad_requests(pipeline, panel, edit, message):
    config, root, replies = pipeline
    render_project(config, root, replies, candidates=1)
    with pytest.raises(comic.ComicError, match=message):
        comic.save_panel_prompt("demo", "ch001", 1, panel, edit, config=config)


def test_panel_prompt_endpoints(tmp_path):
    from fastapi.testclient import TestClient

    from t2vn.server import create_app
    from tests.studio.test_comic_pipeline import prepare_project
    from tests.studio.test_studio import imported

    config, studio = imported(tmp_path)
    root = prepare_project(config, studio.work("demo"))
    render_project(config, root, json.loads((FIX / "replies.json").read_text(encoding="utf-8")), candidates=1)
    http = TestClient(create_app(config), base_url="http://127.0.0.1:7866")
    base = "/api/books/demo/comic/ch001/chapter/1/panel_prompt"
    got = http.get(base, params={"panel": "p001_k1", "profile": "moss"})
    assert got.status_code == 200, got.text
    assert got.json()["format"] == "moss"
    saved = http.post(base, json={"panel": "p001_k1", "edit": {"add": "rain"}, "profile": "moss"})
    assert saved.status_code == 200, saved.text
    assert saved.json()["edit"]["add"] == "rain"
    assert http.post(base, json={"panel": "p001_k1", "edit": {"bogus": 1}}).status_code == 400
    assert http.get(base, params={"panel": "p001_k1", "profile": "nope"}).status_code == 400
    settings = http.get("/api/settings").json()
    assert settings["prompt_formats"]["choices"] == ["auto", "moss", "anima"]
    assert settings["prompt_formats"]["anima_tags"].startswith("masterpiece")


# ---- config.yaml 的 prompt_format／anima_tags ------------------------------------------------

def _raw(tmp_path, **profile):
    root = tmp_path / "proj"
    root.mkdir(exist_ok=True)
    return {"project_root": str(root),
            "book_library": {"path": str(tmp_path / "lib"), "access": "read_only"},
            "comfyui": {"base_url": "http://127.0.0.1:8188", "default_profile": "anima",
                        "profiles": {"anima": dict({"kind": "anima"}, **profile)}}}


def test_config_accepts_prompt_format_and_anima_tags(tmp_path):
    cfg = parse_config(_raw(tmp_path, prompt_format="anima", anima_tags=" masterpiece, @someone "))
    prof = cfg.comfy_profiles["anima"]
    assert prof["prompt_format"] == "anima" and prof["anima_tags"] == "masterpiece, @someone"
    plain = parse_config(_raw(tmp_path)).comfy_profiles["anima"]
    assert plain["prompt_format"] == "" and plain["anima_tags"] == ""
    with pytest.raises(ConfigError, match="prompt_format"):
        parse_config(_raw(tmp_path, prompt_format="json"))
    with pytest.raises(ConfigError, match="anima_tags"):
        parse_config(_raw(tmp_path, anima_tags=["a"]))


def test_comic_cfg_passes_format_to_t2c(pipeline):
    import dataclasses

    from vendor.t2c import comfy as t2c_comfy

    config, root, replies = pipeline
    profiles = dict(config.comfy_profiles)
    profiles["moss"] = dict(profiles.get("moss") or {"kind": "moss"}, prompt_format="anima", anima_tags="tag_a, tag_b")
    custom = dataclasses.replace(config, comfy_profiles=profiles)
    prof = t2c_comfy.resolve_profile(comic.comic_cfg(custom), name="moss")
    assert prof["format"] == "anima" and prof["anima_tags"] == "tag_a, tag_b"
    profiles["moss"] = dict(profiles["moss"], prompt_format="", anima_tags="")     # 空＝沿用 t2c 的（auto）
    prof = t2c_comfy.resolve_profile(comic.comic_cfg(dataclasses.replace(config, comfy_profiles=profiles)), name="moss")
    assert prof["format"] == "moss"


# ---- 頁面與組版的探索用提醒（P4） ------------------------------------------------------------

@needs_p4
def test_pages_and_compose_mention_explore_panels(pipeline, monkeypatch):
    config, root, replies = pipeline
    render_project(config, root, replies, candidates=1)
    add_nobody(root)
    fake_comfy(monkeypatch)
    comic.render_chapter("demo", "ch001", 1, config=config)
    data = comic.pages("demo", "ch001", 1, config)
    assert data["explore"] == [{"id": PANEL, "page": 1, "slot": 3, "explore": ["nobody"], "picked": False}]
    assert data["explore_warning"].startswith("有 1 格用的是沒有卡片的角色")
    out = comic.compose_pages("demo", "ch001", 1, config=config)
    assert out["pages"]                                           # 照樣組版
    assert any(w.startswith("有 1 格用的是沒有卡片的角色") for w in out["warnings"])
    add_card(root)
    assert comic.pages("demo", "ch001", 1, config)["explore"] == []


def test_pages_without_explore_panels(pipeline):
    config, root, replies = pipeline
    render_project(config, root, replies, candidates=1)
    data = comic.pages("demo", "ch001", 1, config)
    assert data["explore"] == [] and data["explore_warning"] == ""


def test_settings_api_saves_prompt_format_and_anima_tags(tmp_path):
    """設定頁存 prompt_format／anima_tags：寫進 config.yaml 的 comfyui.profiles，重新載入還在；不合法的值不寫。"""
    from fastapi.testclient import TestClient

    from t2vn.config import load_config
    from t2vn.server import create_app
    from tests.studio.test_studio import ReplayLLM

    project = tmp_path / "proj"
    project.mkdir()
    library = tmp_path / "lib"
    library.mkdir()
    cfg = project / "config.yaml"
    cfg.write_text("project_root: %s\nbook_library:\n  path: %s\n  access: read_only\n"
                   % (json.dumps(str(project)), json.dumps(str(library))), encoding="utf-8")
    http = TestClient(create_app(load_config(cfg), llm_factory=lambda: ReplayLLM([]), config_path=cfg, port=7866),
                      base_url="http://127.0.0.1:7866")
    body = {"comfyui": {"profiles": {"anima": {"kind": "anima", "prompt_format": "anima", "anima_tags": "masterpiece, @someone"}}}}
    saved = http.put("/api/settings", json=body)
    assert saved.status_code == 200, saved.text
    assert saved.json()["prompt_formats"]["choices"] == ["auto", "moss", "anima"]
    prof = load_config(cfg).comfy_profiles["anima"]
    assert prof["prompt_format"] == "anima" and prof["anima_tags"] == "masterpiece, @someone"
    bad = http.put("/api/settings", json={"comfyui": {"profiles": {"anima": {"prompt_format": "json"}}}})
    assert bad.status_code == 400
    assert load_config(cfg).comfy_profiles["anima"]["prompt_format"] == "anima"


def test_ui_wires_render_tab_and_settings():
    from pathlib import Path

    ui = Path(__file__).resolve().parents[2] / "ui"
    comic_js = (ui / "page_comic.js").read_text(encoding="utf-8")
    for needle in ("panel_prompt", "promptBlock", "存這一格的提示詞", "還原成自動產生的", "整段取代（進階）",
                   "畫到 ${target()} 張", "再加 1 張", "每格再加", "stale_reasons", "只看過期", "只看探索用",
                   "探索用：還沒有", "explore_warning", "探索用：第 ${row.slot} 格"):
        assert needle in comic_js, needle
    for gone in ("補這一格", "加畫一張", "各加畫", "\"補這一頁\""):
        assert gone not in comic_js, gone
    settings_js = (ui / "page_settings.js").read_text(encoding="utf-8")
    assert "prompt_format" in settings_js and "anima_tags" in settings_js and "comfy_prompt_format" in settings_js
    assert "innerHTML" not in comic_js[comic_js.index("const promptBlock"):comic_js.index("/* ------", comic_js.index("const promptBlock"))]
