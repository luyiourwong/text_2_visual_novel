"""CG 定義：``works/<book>/art/cg.json`` 的讀寫，以及 scene graph 裡 ``cg`` 欄位的引用整理（docs/38 §2）。

- :func:`load_cg`：讀定義；沒有檔就是空的定義表。格式不對直接報錯（不默默當成沒有）。
- :func:`save_cg`：先過 schema，舊檔備份到 ``art/_history/``，再寫入（經 ``Config.assert_writable``）。
- :func:`cg_refs`：掃 scene graph，回傳 ``{cg_id: [scene_id, ...]}``（依第一次出現的順序）。
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from . import history as history_mod
from .errors import T2vnError

SCHEMA_VERSION = "0.1"
CG_FILE = ("art", "cg.json")
CG_ID_RE = re.compile(r"^cg_[a-z0-9_]{1,59}$")
UTF8 = "utf-8"


class CgError(T2vnError):
    """``art/cg.json`` 讀不到或格式不對。訊息直接顯示給使用者。"""


def cg_path(work: Path) -> Path:
    return work.joinpath(*CG_FILE)


def empty_doc(book_id: str) -> dict[str, Any]:
    return {"schema_version": SCHEMA_VERSION, "book_id": book_id, "cgs": {}}


def validate_doc(doc: Any) -> list[str]:
    """schema 檢查（``schema/cg.schema.json``），回傳問題清單（``路徑: 訊息``）。"""
    from .schema_check import validate_data

    return [f"{issue.path or '/'}: {issue.message}" for issue in validate_data(doc, "cg")]


def load_cg(work: Path, book_id: str | None = None) -> dict[str, Any]:
    """讀 ``art/cg.json``；不存在 → 空的定義表。JSON 壞掉或 schema 不合 → :class:`CgError`。"""
    path = cg_path(work)
    if not path.is_file():
        return empty_doc(book_id or work.name)
    try:
        doc = json.loads(path.read_text(encoding=UTF8))
    except (OSError, ValueError) as exc:
        raise CgError(f"cannot read art/cg.json: {exc}") from exc
    problems = validate_doc(doc)
    if problems:
        raise CgError("art/cg.json 格式不對：" + "；".join(problems[:5]))
    return doc


def definitions(work: Path) -> dict[str, dict[str, Any]]:
    """只要 ``cgs`` 表（給出圖、清單用）。"""
    return dict(load_cg(work).get("cgs") or {})


def save_cg(config: Any, work: Path, doc: dict[str, Any]) -> dict[str, Any]:
    """驗證後寫入；舊檔先備份到 ``art/_history/``（保留最近 30 份）。"""
    problems = validate_doc(doc)
    if problems:
        raise CgError("CG 設定格式不對：" + "；".join(problems[:5]))
    path = cg_path(work)
    config.assert_writable(path)
    if path.is_file():
        config.assert_writable(path.parent / history_mod.HISTORY_DIR_NAME / path.name)
        history_mod._write_backup(path, path.read_text(encoding=UTF8), None)
        history_mod.prune_history(path, history_mod.DEFAULT_MAX_HISTORY)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding=UTF8)
    return doc


def cg_refs(scene_docs: list[dict[str, Any]]) -> dict[str, list[str]]:
    """``{cg_id: [scene_id, ...]}``：narration／dialogue 行的 ``cg``，依第一次出現排序，scene_id 去重。"""
    refs: dict[str, list[str]] = {}
    for doc in scene_docs or []:
        if not isinstance(doc, dict):
            continue
        for scene in doc.get("scenes") or []:
            if not isinstance(scene, dict):
                continue
            scene_id = str(scene.get("scene_id") or "")
            for line in scene.get("lines") or []:
                if not isinstance(line, dict) or line.get("type") not in ("narration", "dialogue"):
                    continue
                cg_id = line.get("cg")
                if not isinstance(cg_id, str) or not CG_ID_RE.match(cg_id):
                    continue
                used = refs.setdefault(cg_id, [])
                if scene_id and scene_id not in used:
                    used.append(scene_id)
    return refs


def display_name(cg_id: str, entry: dict[str, Any] | None, lang: str) -> str:
    """顯示名：指定語言 → 第一個語言 → id。"""
    names = entry.get("names") if isinstance(entry, dict) and isinstance(entry.get("names"), dict) else {}
    value = names.get(lang)
    if isinstance(value, str) and value:
        return value
    for other in names.values():
        if isinstance(other, str) and other:
            return other
    return cg_id
