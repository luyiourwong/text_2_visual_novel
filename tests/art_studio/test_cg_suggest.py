"""CG 第 5 階段（docs/38 §6）：CG 建議任務、檢查、採用與略過。"""
from __future__ import annotations

import json

from t2vn import cg_suggest
from tests.art_studio.test_art_studio import make_http
from tests.studio.test_studio import wait_job

GOOD = {"scene_id": "ch001_sc01", "from": 1, "to": 2, "slug": "dock_leave", "name": "碼頭出發", "chars": ["lao_zhang"],
        "tags": "1boy, from behind, dock", "desc": "An old man walks away along the dock.", "why": "開場"}


def _reply(*items):
    return json.dumps({"suggestions": list(items)}, ensure_ascii=False)


def _scene_doc(http):
    return http.get("/api/books/demo/chapters/1").json()["scenes"]


def _run(http):
    started = http.post("/api/books/demo/jobs", json={"kind": "cg_suggest", "chapters": [1]}).json()
    return wait_job(http, started["id"])


def _doc(http):
    return http.get("/api/books/demo/chapters/1/cg-suggestions").json()["doc"]


# ---------------------------------------------------------------- 檢查（不經 LLM）


def _check(http, items, limit=2, existing=()):
    cast = http.get("/api/books/demo/cast").json()
    return cg_suggest.check_suggestions({"suggestions": items}, _scene_doc(http), cast, limit, set(existing))


def test_check_rejects_bad_items(tmp_path):
    http, _, _ = make_http(tmp_path)
    lines = len(_scene_doc(http)["scenes"][0]["lines"])
    bad = [
        {**GOOD, "scene_id": "ch001_sc09"},
        {**GOOD, "to": lines + 1},
        {**GOOD, "chars": ["player"]},
        {**GOOD, "chars": ["nobody"]},
        {**GOOD, "slug": "Dock-Leave"},
        {**GOOD, "desc": ""},
    ]
    checked = _check(http, bad)
    assert checked.suggestions == []
    text = "\n".join(checked.issues)
    for needle in ("不存在", "不在這場", "player", "nobody", "slug", "desc"):
        assert needle in text, needle
    assert "頂層要有 suggestions" in cg_suggest.check_suggestions({}, _scene_doc(http), {}, 2, set()).issues[0]


def test_check_expands_dedupes_ids_overlap_and_limit(tmp_path):
    http, _, _ = make_http(tmp_path)
    checked = _check(http, [GOOD, {**GOOD, "from": 2, "to": 3}], existing={"cg_ch001_dock_leave"})
    assert checked.issues == ["第 2 條（ch001_sc01）：和前面的建議範圍重疊"]
    first = checked.suggestions[0]
    assert first["cg_id"] == "cg_ch001_dock_leave_2" and any("改成" in n for n in checked.notes)
    assert (first["first_line"], first["last_line"], first["location_id"], first["time_of_day"]) == (1, 2, "dock", "dawn")
    assert first["names"] == {"zh-TW": "碼頭出發"} and first["desc_en"].startswith("An old man") and first["reason"] == "開場"
    assert first["first_text"] == _scene_doc(http)["scenes"][0]["lines"][0]["text"]

    many = _check(http, [GOOD, {**GOOD, "from": 3, "to": 3, "slug": "b"}], limit=1)
    assert len(many.suggestions) == 1 and any("上限" in n for n in many.notes)


def test_check_refuses_overlap_with_existing_cg(tmp_path):
    http, _, _ = make_http(tmp_path)
    doc = _scene_doc(http)
    doc["scenes"][0]["lines"][1]["cg"] = "cg_manual"
    http.put("/api/books/demo/chapters/1/scenes", json={"doc": doc})
    checked = _check(http, [GOOD])
    assert checked.suggestions == [] and "已有 CG" in checked.issues[0]


# ---------------------------------------------------------------- 任務＋採用


def test_job_repairs_then_accept_writes_scene_and_cg_json(tmp_path):
    http, config, _ = make_http(tmp_path, replies=["不是 JSON", _reply(GOOD)])
    assert _run(http)["status"] == "done"
    work = config.works_dir / "demo"
    assert sorted(p.name for p in (work / "art" / "cg_suggestions" / "_raw").iterdir()) == ["ch001_r1.json", "ch001_r2.json"]
    doc = _doc(http)
    assert doc["chapter_id"] == "ch001" and [s["status"] for s in doc["suggestions"]] == ["pending"]

    url = "/api/books/demo/chapters/1/cg-suggestions/s1/accept"
    result = http.post(url, json={"tags": "1boy, from behind, dock, fog"}).json()
    assert result["suggestion"]["status"] == "accepted"
    lines = result["chapter"]["scenes"]["scenes"][0]["lines"]
    assert [line.get("cg") for line in lines[:3]] == ["cg_ch001_dock_leave", "cg_ch001_dock_leave", None]
    entry = json.loads((work / "art" / "cg.json").read_text(encoding="utf-8"))["cgs"]["cg_ch001_dock_leave"]
    assert entry["origin"] == "llm_suggest" and entry["chapter_id"] == "ch001" and entry["tags"].endswith("fog")
    assert entry["location_id"] == "dock" and entry["names"] == {"zh-TW": "碼頭出發"}
    assert _doc(http)["suggestions"][0]["status"] == "accepted"
    assert http.post(url, json={}).status_code == 400  # 不能重複採用


def test_accept_refused_when_scene_changed(tmp_path):
    http, config, _ = make_http(tmp_path, replies=[_reply(GOOD)])
    _run(http)
    doc = _scene_doc(http)
    doc["scenes"][0]["lines"][0]["text"] = doc["scenes"][0]["lines"][0]["text"] + "（改）"
    http.put("/api/books/demo/chapters/1/scenes", json={"doc": doc})
    response = http.post("/api/books/demo/chapters/1/cg-suggestions/s1/accept", json={})
    assert response.status_code == 400 and "改過" in response.json()["error"]
    assert not (config.works_dir / "demo" / "art" / "cg.json").exists()
    assert all("cg" not in line for line in _scene_doc(http)["scenes"][0]["lines"])


def test_accept_reuses_existing_definition_and_reject(tmp_path):
    http, config, _ = make_http(tmp_path, replies=[_reply(GOOD, {**GOOD, "from": 3, "to": 3, "slug": "second"})])
    http.put("/api/books/demo/art/cg/cg_old", json={"name": "舊的", "chars": [], "desc_en": "Old one", "tags": ""})
    _run(http)
    accepted = http.post("/api/books/demo/chapters/1/cg-suggestions/s1/accept", json={"cg_id": "cg_old"}).json()
    assert accepted["suggestion"]["cg_id"] == "cg_old"
    cgs = json.loads((config.works_dir / "demo" / "art" / "cg.json").read_text(encoding="utf-8"))["cgs"]
    assert list(cgs) == ["cg_old"] and cgs["cg_old"]["origin"] == "manual"  # 既有定義不覆蓋
    rejected = http.post("/api/books/demo/chapters/1/cg-suggestions/s2/reject").json()["suggestion"]
    assert rejected["status"] == "rejected"
    assert http.post("/api/books/demo/chapters/1/cg-suggestions/s2/reject").status_code == 400


def test_last_round_drops_invalid_items_and_rerun_keeps_accepted(tmp_path):
    bad = {**GOOD, "from": 3, "to": 3, "chars": ["player"], "slug": "bad"}
    http, config, _ = make_http(tmp_path, replies=[_reply(GOOD, bad)] * 3 + [_reply({**GOOD, "from": 3, "to": 3, "slug": "again"})])
    assert _run(http)["status"] == "done"
    assert [s["cg_id"] for s in _doc(http)["suggestions"]] == ["cg_ch001_dock_leave"]
    http.post("/api/books/demo/chapters/1/cg-suggestions/s1/accept", json={})
    _run(http)  # 重跑：已採用的保留，其餘換新
    assert [(s["suggestion_id"], s["status"], s["cg_id"]) for s in _doc(http)["suggestions"]] == [
        ("s1", "accepted", "cg_ch001_dock_leave"), ("s2", "pending", "cg_ch001_again")]


def test_max_per_chapter_zero_skips_llm(tmp_path):
    http, config, _ = make_http(tmp_path)
    assert http.get("/api/books/demo/art/style").json()["cg_max_per_chapter"] == 2
    saved = http.put("/api/books/demo/art/style", json={"cg_max_per_chapter": "0", "cg_extra": "cinematic"}).json()
    assert (saved["cg_max_per_chapter"], saved["cg_extra"]) == (0, "cinematic")
    assert http.put("/api/books/demo/art/style", json={"cg_max_per_chapter": 11}).status_code == 400
    assert _run(http)["status"] == "done"  # ReplayLLM 沒有回覆可用；呼叫了就會失敗
    assert _doc(http)["suggestions"] == []


def test_missing_scenes_is_skipped(tmp_path):
    http, _, _ = make_http(tmp_path)
    started = http.post("/api/books/demo/jobs", json={"kind": "cg_suggest", "chapters": [2]}).json()
    assert wait_job(http, started["id"])["status"] == "done"
    assert http.get("/api/books/demo/chapters/2/cg-suggestions").json()["doc"] is None
