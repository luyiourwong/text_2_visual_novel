"""CG 第 4 階段（docs/38 §5）：素材頁 CG 設定 API、校對頁的未定義提醒、存檔保留 cg 欄位。"""
from __future__ import annotations

import json

from tests.art_studio.test_art_studio import make_http

ENTRY = {"name": "碼頭清晨", "chars": ["lao_zhang"], "location_id": "dock", "time_of_day": "dawn",
         "tags": "1boy, from behind, ropes", "desc_en": "An old man coils a rope on the dock at dawn", "notes": ""}


def _chapter(http):
    return http.get("/api/books/demo/chapters/1").json()


def _put_scene_cg(http, cg_id, rows=(0,)):
    data = _chapter(http)
    doc = data["scenes"]
    for index in rows:
        doc["scenes"][0]["lines"][index]["cg"] = cg_id
    return http.put("/api/books/demo/chapters/1/scenes", json={"doc": doc})


def test_create_list_preview_and_delete(tmp_path):
    http, config, _ = make_http(tmp_path)
    empty = http.get("/api/books/demo/art/cg").json()
    assert empty["cgs"] == [] and [c["id"] for c in empty["characters"]] == ["lao_zhang"] and "dock" in empty["locations"]
    assert set(empty["times"]) == {"dawn", "morning", "day", "dusk", "night"}

    preview = http.post("/api/books/demo/art/cg/preview", json={"cg_id": "cg_x", "entry": ENTRY}).json()
    assert preview["positive"].endswith("at dawn.") and "1boy" in preview["positive"]

    saved = http.put("/api/books/demo/art/cg/cg_ch001_rope", json=ENTRY).json()
    assert saved["names"] == {"zh-TW": "碼頭清晨"} and saved["origin"] == "manual" and "notes" not in saved
    row = http.get("/api/books/demo/art/cg").json()["cgs"][0]
    assert row["cg_id"] == "cg_ch001_rope" and row["defined"] and row["used_in"] == [] and row["prompt"]["positive"]

    assert http.delete("/api/books/demo/art/cg/cg_ch001_rope").json() == {"still_used_in": []}
    assert http.get("/api/books/demo/art/cg").json()["cgs"] == []
    assert http.delete("/api/books/demo/art/cg/cg_ch001_rope").status_code == 400


def test_save_rejects_bad_input(tmp_path):
    http, _, _ = make_http(tmp_path)
    assert http.put("/api/books/demo/art/cg/bg_wrong", json=ENTRY).status_code == 400
    assert "desc_en" in http.put("/api/books/demo/art/cg/cg_a1", json={**ENTRY, "desc_en": " "}).json()["error"]
    assert http.put("/api/books/demo/art/cg/cg_a1", json={**ENTRY, "name": ""}).status_code == 400
    assert http.put("/api/books/demo/art/cg/cg_a1", json={**ENTRY, "chars": ["player"]}).status_code == 400
    assert "error" in http.post("/api/books/demo/art/cg/preview", json={"entry": {**ENTRY, "desc_en": ""}}).json()


def test_scene_cg_warning_save_keeps_field_and_overview_lists_undefined(tmp_path):
    http, config, _ = make_http(tmp_path)
    response = _put_scene_cg(http, "cg_ch001_rope", rows=(0, 1))
    assert response.status_code == 200
    saved = response.json()
    assert [line.get("cg") for line in saved["doc"]["scenes"][0]["lines"][:2]] == ["cg_ch001_rope"] * 2
    warnings = [i for i in saved["issues"] if "cg_ch001_rope" in i["message"]]
    assert [(i["level"], i["scene"], i["line"]) for i in warnings] == [("warning", 0, 0), ("warning", 0, 1)]

    row = http.get("/api/books/demo/art/cg").json()["cgs"][0]
    assert (row["cg_id"], row["defined"], row["used_in"]) == ("cg_ch001_rope", False, ["ch001_sc01"])

    http.put("/api/books/demo/art/cg/cg_ch001_rope", json=ENTRY)
    assert not [i for i in _chapter(http)["issues"] if "cg_ch001_rope" in i["message"]]
    # 被引用中：可以刪（回報仍引用的場），但不能改名
    assert http.put("/api/books/demo/art/cg/cg_ch001_new", json={**ENTRY, "rename_from": "cg_ch001_rope"}).status_code == 400
    assert http.delete("/api/books/demo/art/cg/cg_ch001_rope").json() == {"still_used_in": ["ch001_sc01"]}


def test_rename_unused_cg_keeps_origin(tmp_path):
    http, config, _ = make_http(tmp_path)
    http.put("/api/books/demo/art/cg/cg_old_one", json=ENTRY)
    http.put("/api/books/demo/art/cg/cg_new_one", json={**ENTRY, "name": "改名", "rename_from": "cg_old_one"})
    ids = [r["cg_id"] for r in http.get("/api/books/demo/art/cg").json()["cgs"]]
    assert ids == ["cg_new_one"]
    work = config.works_dir / "demo"
    entry = json.loads((work / "art" / "cg.json").read_text(encoding="utf-8"))["cgs"]["cg_new_one"]
    assert entry["names"] == {"zh-TW": "改名"} and entry["origin"] == "manual"


def test_direction_line_with_cg_blocks_save(tmp_path):
    http, _, _ = make_http(tmp_path)
    data = _chapter(http)
    data["scenes"]["scenes"][0]["lines"].append({"type": "direction", "effect": "shake", "cg": "cg_ch001_rope"})
    assert http.put("/api/books/demo/chapters/1/scenes", json={"doc": data["scenes"]}).status_code == 400
