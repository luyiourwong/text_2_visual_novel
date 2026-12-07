"""CG 差分（docs/38 §10）：variant_of 的檢查、繼承、素材頁 API。"""
from __future__ import annotations

import json

from t2vn import cg_defs
from tests.art_studio.test_art_studio import make_http

BASE = {"name": "掰手腕", "chars": ["lao_zhang"], "location_id": "dock", "time_of_day": "dawn",
        "tags": "1boy, arm wrestling, table", "desc_en": "Two people arm wrestle at a table.", "notes": "本體"}


def _doc(cgs):
    return {"schema_version": "0.1", "book_id": "demo", "cgs": cgs}


def test_schema_and_one_level_rule():
    base = {"names": {"zh-TW": "本體"}, "chars": [], "desc_en": "x"}
    assert cg_defs.validate_doc(_doc({"cg_a": base, "cg_b": {"variant_of": "cg_a"}})) == []
    assert cg_defs.validate_doc(_doc({"cg_a": {"names": {"zh-TW": "缺 desc"}, "chars": []}}))   # 本體仍要必填欄位
    assert "沒有定義" in cg_defs.validate_doc(_doc({"cg_b": {"variant_of": "cg_a"}}))[0]
    assert "自己" in cg_defs.validate_doc(_doc({"cg_a": {"variant_of": "cg_a"}}))[0]
    two = _doc({"cg_a": base, "cg_b": {"variant_of": "cg_a"}, "cg_c": {"variant_of": "cg_b"}})
    assert "只有一層" in cg_defs.validate_doc(two)[0]


def test_resolve_inherits_missing_fields_only():
    cgs = {"cg_a": {"names": {"zh-TW": "掰手腕", "en": "Arm"}, "chars": ["x"], "location_id": "dock", "tags": "1boy",
                    "desc_en": "Base.", "origin": "manual", "notes": "n", "chapter_id": "ch001"},
           "cg_b": {"variant_of": "cg_a", "chars": [], "desc_en": "Mine.", "origin": "llm_suggest"}}
    got = cg_defs.resolve("cg_b", cgs)
    assert got == {"variant_of": "cg_a", "names": {"zh-TW": "掰手腕（差分）", "en": "Arm（差分）"}, "chars": ["x"],
                   "location_id": "dock", "tags": "1boy", "desc_en": "Mine.", "origin": "llm_suggest"}
    assert cg_defs.resolve("cg_a", cgs) == cgs["cg_a"] and cg_defs.resolve("cg_z", cgs) is None
    assert cg_defs.base_of("cg_b", cgs) == "cg_a" and cg_defs.base_of("cg_a", cgs) == "cg_a"
    assert cg_defs.variants_of("cg_a", cgs) == ["cg_b"]


def test_api_variant_inherits_in_list_and_preview(tmp_path):
    http, config, _ = make_http(tmp_path)
    http.put("/api/books/demo/art/cg/cg_arm", json=BASE)
    preview = http.post("/api/books/demo/art/cg/preview", json={"cg_id": "cg_arm_2", "entry": {"variant_of": "cg_arm"}}).json()
    assert "arm wrestling" in preview["positive"] and preview["positive"].endswith("at a table.")
    saved = http.put("/api/books/demo/art/cg/cg_arm_2", json={"variant_of": "cg_arm", "name": "", "chars": [],
                                                              "tags": "", "desc_en": "", "notes": ""}).json()
    assert saved == {"variant_of": "cg_arm", "origin": "manual"}
    rows = http.get("/api/books/demo/art/cg").json()["cgs"]
    assert [(r["cg_id"], r["variant_of"]) for r in rows] == [("cg_arm", None), ("cg_arm_2", "cg_arm")]
    variant = rows[1]
    assert variant["name"] == "掰手腕（差分）" and variant["resolved"]["chars"] == ["lao_zhang"]
    assert "arm wrestling" in variant["prompt"]["positive"]
    raw = json.loads((config.works_dir / "demo" / "art" / "cg.json").read_text(encoding="utf-8"))["cgs"]["cg_arm_2"]
    assert raw == {"variant_of": "cg_arm", "origin": "manual"}   # 檔案裡只存自己的欄位


def test_api_rules_delete_rename_and_nesting(tmp_path):
    http, config, _ = make_http(tmp_path)
    http.put("/api/books/demo/art/cg/cg_arm", json=BASE)
    http.put("/api/books/demo/art/cg/cg_other", json={**BASE, "name": "別張"})
    http.put("/api/books/demo/art/cg/cg_arm_2", json={"variant_of": "cg_arm"})
    assert "差分" in http.delete("/api/books/demo/art/cg/cg_arm").json()["error"]       # 有差分的本體不能刪
    assert http.put("/api/books/demo/art/cg/cg_x", json={"variant_of": "cg_arm_2"}).status_code == 400   # 只有一層
    assert http.put("/api/books/demo/art/cg/cg_arm", json={**BASE, "variant_of": "cg_other"}).status_code == 400
    assert http.put("/api/books/demo/art/cg/cg_y", json={"variant_of": "cg_nope"}).status_code == 400
    assert http.put("/api/books/demo/art/cg/cg_z", json={"name": "", "desc_en": "x"}).status_code == 400  # 本體要名稱
    http.put("/api/books/demo/art/cg/cg_wrestle", json={**BASE, "rename_from": "cg_arm"})   # 本體改名，差分跟著改
    cgs = json.loads((config.works_dir / "demo" / "art" / "cg.json").read_text(encoding="utf-8"))["cgs"]
    assert "cg_arm" not in cgs and cgs["cg_arm_2"]["variant_of"] == "cg_wrestle"
    assert http.delete("/api/books/demo/art/cg/cg_arm_2").json() == {"still_used_in": []}
    assert http.delete("/api/books/demo/art/cg/cg_wrestle").status_code == 200


def test_variant_generates_with_inherited_prompt(tmp_path):
    http, config, fake = make_http(tmp_path)
    http.put("/api/books/demo/art/cg/cg_arm", json=BASE)
    http.put("/api/books/demo/art/cg/cg_arm_2", json={"variant_of": "cg_arm", "desc_en": "A different opponent."})
    data = http.get("/api/books/demo/chapters/1").json()
    data["scenes"]["scenes"][0]["lines"][0]["cg"] = "cg_arm_2"
    http.put("/api/books/demo/chapters/1/scenes", json={"doc": data["scenes"]})
    assets = {a["asset_id"]: a for a in http.post("/api/books/demo/art/refresh").json()["assets"]}
    assert assets["cg_arm_2"]["kind"] == "cg" and assets["cg_arm_2"]["names"]["zh-TW"] == "掰手腕（差分）"
