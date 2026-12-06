"""網頁匯入的書（只有 works/<id>/book.json、沒寫進 config.yaml）也要找得到（2026-12-06：匯出報 unknown book_id）。"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from t2vn.config import ConfigError, parse_config


def _config(tmp_path: Path):
    lib = tmp_path / "library"
    lib.mkdir()
    return parse_config({"project_root": str(tmp_path / "proj"), "book_library": {"path": str(lib), "access": "read_only"}})


def test_book_falls_back_to_work_book_json(tmp_path):
    config = _config(tmp_path)
    work = config.works_dir / "book_abc123"
    work.mkdir(parents=True)
    (work / "book.json").write_text(json.dumps({"book_id": "book_abc123", "lang": "zh-TW", "display_name": {"zh-TW": "示範"},
                                                "source": {"kind": "library", "dir_name": "示範書"}}, ensure_ascii=False), encoding="utf-8")
    book = config.book("book_abc123")
    assert (book.book_id, book.lang, book.source_dir, book.display_name) == ("book_abc123", "zh-TW", "示範書", {"zh-TW": "示範"})
    assert config.work_dir("book_abc123") == work


@pytest.mark.parametrize("book_id", ["missing_book", "../escape", "Bad"])
def test_unknown_book_still_raises(tmp_path, book_id):
    with pytest.raises(ConfigError, match="unknown book_id"):
        _config(tmp_path).book(book_id)
