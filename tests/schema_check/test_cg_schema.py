"""CG 的資料格式（docs/38 §2）：行的 cg 欄位、art/cg.json、art/cg_suggestions/chNNN.json。"""
from __future__ import annotations

import copy

import pytest

from t2vn.schema_check import guess_kind, validate_data

LINES = [
    {"type": "narration", "text": "浪頭整個打上甲板。", "source_para": 31, "cg": "cg_ch003_deck_wave"},
    {"type": "dialogue", "speaker": "lin_wan", "expr": "worried", "text": "抓緊！", "source_para": 32,
     "cg": "cg_ch003_deck_wave"},
    {"type": "direction", "effect": "shake"},
    {"type": "narration", "text": "船穩住了。", "source_para": 33},
]


def _scene_doc(lines):
    return {"schema_version": "0.1", "book_id": "book_6fb11f", "chapter_id": "ch003", "lang": "zh-TW",
            "scenes": [{"scene_id": "ch003_sc02", "location_id": "ship_deck", "time_of_day": "night",
                        "bg": {"asset_id": "bg_ship_deck_night"}, "lines": lines}]}


CG_DOC = {"schema_version": "0.1", "book_id": "book_6fb11f", "cgs": {
    "cg_ch003_deck_wave": {"names": {"zh-TW": "浪打上甲板"}, "chars": ["lin_wan"], "location_id": "ship_deck",
                           "time_of_day": "night", "tags": "1girl, wet", "desc_en": "A girl clings to a rope.",
                           "origin": "llm_suggest", "chapter_id": "ch003", "notes": ""}}}

SUGGESTIONS = {"schema_version": "0.1", "book_id": "book_6fb11f", "chapter_id": "ch003",
               "created": "2026-12-07T10:00:00+08:00", "suggestions": [
                   {"suggestion_id": "s1", "status": "pending", "scene_id": "ch003_sc02", "first_line": 1,
                    "last_line": 2, "first_text": "浪頭整個打上甲板。", "cg_id": "cg_ch003_deck_wave",
                    "names": {"zh-TW": "浪打上甲板"}, "chars": ["lin_wan"], "tags": "1girl",
                    "desc_en": "A girl clings to a rope.", "reason": "本章高峰"}]}


def test_scene_lines_accept_cg_field():
    assert validate_data(_scene_doc(LINES), "scene") == []


def test_scene_without_cg_still_valid():
    lines = [{k: v for k, v in line.items() if k != "cg"} for line in LINES]
    assert validate_data(_scene_doc(lines), "scene") == []


@pytest.mark.parametrize("bad", ["bg_deck", "cg_", "CG_deck", "cg_Deck"])
def test_scene_rejects_bad_cg_id(bad):
    lines = copy.deepcopy(LINES)
    lines[0]["cg"] = bad
    assert validate_data(_scene_doc(lines), "scene")


def test_direction_line_cannot_carry_cg():
    lines = copy.deepcopy(LINES)
    lines[2]["cg"] = "cg_ch003_deck_wave"
    assert validate_data(_scene_doc(lines), "scene")


def test_cg_doc_ok_and_minimal():
    assert validate_data(CG_DOC, "cg") == []
    minimal = {"schema_version": "0.1", "book_id": "book_6fb11f",
               "cgs": {"cg_x1": {"names": {"zh-TW": "空景"}, "chars": [], "desc_en": "An empty harbor."}}}
    assert validate_data(minimal, "cg") == []


@pytest.mark.parametrize("mutate", [
    lambda d: d["cgs"]["cg_ch003_deck_wave"].update(chars=["player"]),
    lambda d: d["cgs"]["cg_ch003_deck_wave"].update(desc_en=""),
    lambda d: d["cgs"]["cg_ch003_deck_wave"].update(time_of_day="noon"),
    lambda d: d["cgs"]["cg_ch003_deck_wave"].update(prompt="x"),
    lambda d: d["cgs"].update({"bg_wrong": d["cgs"]["cg_ch003_deck_wave"]}),
])
def test_cg_doc_rejects(mutate):
    data = copy.deepcopy(CG_DOC)
    mutate(data)
    assert validate_data(data, "cg")


def test_suggestions_ok_and_bad_status():
    assert validate_data(SUGGESTIONS, "cg_suggestions") == []
    data = copy.deepcopy(SUGGESTIONS)
    data["suggestions"][0]["status"] = "maybe"
    assert validate_data(data, "cg_suggestions")


def test_guess_kind_cg_files():
    assert guess_kind("works/b/art/cg.json") == "cg"
    assert guess_kind("works/b/art/cg_suggestions/ch003.json") == "cg_suggestions"
    assert guess_kind("works/b/cg.json") is None
