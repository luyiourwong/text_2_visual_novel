"""CG 建議任務（docs/38 §2.3、§6）：請 LLM 從一章挑出值得畫成整頁 CG 的段落。

- :func:`build_messages`：系統提示詞（``prompts/cg_suggest_system.md``）＋本章劇本（每行附 1 起算行號）、角色、地點、上限、已有的 ``cg``。
- :func:`check_suggestions`：逐條檢查精簡輸出，合格的展開成 §2.3 的建議；不合格的回問題清單。
- :func:`suggest_chapter`：呼叫 LLM，有問題回饋修正（最多 ``max_repairs`` 輪）；最後一輪仍不合格的條目丟掉並記錄。
- :func:`suggest_chapter_to_disk`：讀檔、跑建議、寫 ``art/cg_suggestions/chNNN.json`` 與 ``_raw/``。
- :func:`accept_suggestion`／:func:`reject_suggestion`：採用（寫場景的 ``cg`` 與 ``cg.json``）或略過。

建議檔本身不改任何劇本；只有採用時才動 scene graph。
"""
from __future__ import annotations

import datetime
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from . import art_gen, cg_defs
from .annotate import AnnotateError, parse_response
from .art_prompts import merge_art
from .errors import T2vnError
from .llm import LlmError, LlmFn, RunHooks, call_llm

REPO_ROOT = Path(__file__).resolve().parents[1]
SYSTEM_PROMPT_FILE = REPO_ROOT / "prompts" / "cg_suggest_system.md"
SCHEMA_VERSION = "0.1"
PLAYER_ID = "player"
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_]*$")
TEXT_LINES = ("narration", "dialogue")
TIMES = {"dawn", "morning", "day", "dusk", "night"}
MAX_ID_LEN = 62  # cg_ 之後最多 59 字
APPEARANCE_CHARS = 160
UTF8 = "utf-8"


class CgSuggestError(T2vnError):
    """建議失敗或採用失敗。``issues``／``raw``／``history`` 同標註的 ``AnnotateError``。"""

    def __init__(self, message: str, issues: list[str] | None = None, raw: list[str] | None = None,
                 history: list[list[str]] | None = None):
        super().__init__(message)
        self.issues = issues or []
        self.raw = raw or []
        self.history = history or []


# ---------------------------------------------------------------- 路徑與讀寫


def suggestions_dir(work: Path) -> Path:
    return work / "art" / "cg_suggestions"


def suggestions_path(work: Path, chapter_id: str) -> Path:
    return suggestions_dir(work) / f"{chapter_id}.json"


def load_suggestions(work: Path, chapter_id: str) -> dict[str, Any] | None:
    path = suggestions_path(work, chapter_id)
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding=UTF8))
    except (OSError, ValueError) as exc:
        raise CgSuggestError(f"讀不到 {path.name}：{exc}") from exc


def save_suggestions(config: Any, work: Path, doc: dict[str, Any]) -> None:
    from .schema_check import validate_data

    problems = [f"{i.path or '/'}: {i.message}" for i in validate_data(doc, "cg_suggestions")]
    if problems:
        raise CgSuggestError("CG 建議格式不對：" + "；".join(problems[:5]))
    path = config.assert_writable(suggestions_path(work, doc["chapter_id"]))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding=UTF8)


def max_per_chapter(art: dict[str, Any] | None) -> int:
    value = (merge_art(art).get("cg") or {}).get("max_per_chapter", 2)
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 2


# ---------------------------------------------------------------- 提示詞


def _name(char: dict[str, Any] | None, lang: str, fallback: str) -> str:
    names = (char or {}).get("names") or {}
    return names.get(lang) or next(iter(names.values()), fallback)


def _line_text(line: dict[str, Any], cast_doc: dict[str, Any], lang: str) -> str:
    kind = line.get("type")
    if kind == "narration":
        return f"旁白：{line.get('text', '')}"
    if kind == "dialogue":
        speaker = str(line.get("speaker") or "")
        return f"{_name(cast_doc.get('characters', {}).get(speaker), lang, speaker)}（{speaker}）：{line.get('text', '')}"
    if kind == "choice":
        return f"（選項：{line.get('prompt', '')}）"
    return f"（演出：{line.get('effect', '')}）"


def build_messages(scene_doc: dict[str, Any], cast_doc: dict[str, Any], art: dict[str, Any] | None, limit: int,
                   lang: str = "zh-TW", system_prompt_file: str | Path = SYSTEM_PROMPT_FILE) -> list[dict[str, str]]:
    system = Path(system_prompt_file).read_text(encoding=UTF8)
    chapter_id = scene_doc.get("chapter_id", "")
    art_chars = (merge_art(art).get("characters") or {})
    in_chapter: list[str] = []
    for scene in scene_doc.get("scenes", []):
        for member in scene.get("cast") or []:
            if member.get("char_id") not in in_chapter:
                in_chapter.append(member.get("char_id"))
        for line in scene.get("lines", []):
            if line.get("type") == "dialogue" and line.get("speaker") not in in_chapter:
                in_chapter.append(line.get("speaker"))
    roster = []
    for char_id in in_chapter:
        if not char_id or char_id == PLAYER_ID:
            continue
        char = cast_doc.get("characters", {}).get(char_id)
        if not char:
            continue
        entry: dict[str, Any] = {"id": char_id, "name": _name(char, lang, char_id), "role": char.get("role")}
        tags = (art_chars.get(char_id) or {}).get("tags")
        if isinstance(tags, str) and tags.strip():
            entry["appearance"] = tags.strip()[:APPEARANCE_CHARS]
        roster.append(json.dumps(entry, ensure_ascii=False))
    locations = list(dict.fromkeys(s.get("location_id") for s in scene_doc.get("scenes", []) if s.get("location_id")))
    taken = [f"{scene['scene_id']} 第 {n} 行：{line['cg']}"
             for scene in scene_doc.get("scenes", []) for n, line in enumerate(scene.get("lines", []), 1)
             if isinstance(line.get("cg"), str)]
    script = []
    for scene in scene_doc.get("scenes", []):
        head = f"## {scene.get('scene_id')}（地點 {scene.get('location_id') or '?'}，時段 {scene.get('time_of_day') or '?'}）"
        body = [f"[{n}] {'★' + line['cg'] + ' ' if isinstance(line.get('cg'), str) else ''}{_line_text(line, cast_doc, lang)}"
                for n, line in enumerate(scene.get("lines", []), 1)]
        script.append("\n".join([head] + body))
    parts = [
        f"# 本章\nchapter_id: {chapter_id}\n本章上限：{limit} 張",
        "# 角色表（chars 只能用這些 id）\n" + ("\n".join(roster) or "（無）"),
        "# 地點\n" + (", ".join(locations) or "（無）"),
        "# 已有 CG 的行（不可重疊；劇本裡以 ★ 標出）\n" + ("\n".join(taken) or "（無）"),
        "# 劇本\n" + "\n\n".join(script),
        "請依規則輸出 JSON。",
    ]
    return [{"role": "system", "content": system}, {"role": "user", "content": "\n\n".join(parts)}]


# ---------------------------------------------------------------- 檢查與展開


@dataclass
class Checked:
    suggestions: list[dict[str, Any]]
    issues: list[str]  # 要回給 LLM 修正的
    notes: list[str] = field(default_factory=list)  # 程式自己處理掉的（改 id、截掉超量）


def _unique_id(base: str, taken: set[str]) -> str:
    base = base[:MAX_ID_LEN]
    if base not in taken:
        return base
    n = 2
    while True:
        suffix = f"_{n}"
        candidate = base[: MAX_ID_LEN - len(suffix)] + suffix
        if candidate not in taken:
            return candidate
        n += 1


def check_suggestions(data: dict[str, Any], scene_doc: dict[str, Any], cast_doc: dict[str, Any], limit: int,
                      existing_ids: set[str], lang: str = "zh-TW") -> Checked:
    """§6 的程式檢查。合格的條目依序展開成 §2.3 的建議（``status: pending``）。"""
    items = data.get("suggestions")
    if not isinstance(items, list):
        return Checked([], ["頂層要有 suggestions 陣列（沒有建議就給空陣列）"])
    chapter_id = scene_doc.get("chapter_id", "")
    scenes = {s.get("scene_id"): s for s in scene_doc.get("scenes", [])}
    characters = cast_doc.get("characters", {})
    used: dict[str, set[int]] = {}
    taken_ids = set(existing_ids)
    out: list[dict[str, Any]] = []
    issues: list[str] = []
    notes: list[str] = []
    for index, item in enumerate(items, 1):
        where = f"第 {index} 條"
        if not isinstance(item, dict):
            issues.append(f"{where}：必須是物件")
            continue
        problems: list[str] = []
        scene_id = item.get("scene_id")
        scene = scenes.get(scene_id)
        if scene is None:
            issues.append(f"{where}：scene_id {scene_id!r} 不存在")
            continue
        where = f"第 {index} 條（{scene_id}）"
        lines = scene.get("lines", [])
        start, end = item.get("from"), item.get("to")
        if not (isinstance(start, int) and isinstance(end, int)) or isinstance(start, bool) or isinstance(end, bool):
            problems.append("from／to 必須是整數行號")
        elif not 1 <= start <= end <= len(lines):
            problems.append(f"行號範圍 {start}–{end} 不在這場的 1–{len(lines)} 內（或 from > to）")
        else:
            span = lines[start - 1 : end]
            if not any(line.get("type") in TEXT_LINES for line in span):
                problems.append(f"第 {start}–{end} 行沒有旁白或台詞")
            clash = [start + i for i, line in enumerate(span) if isinstance(line.get("cg"), str)]
            if clash:
                problems.append(f"和已有 CG 的行重疊（第 {', '.join(map(str, clash))} 行）")
            mine = set(range(start, end + 1))
            if mine & used.get(scene_id, set()):
                problems.append("和前面的建議範圍重疊")
        slug = item.get("slug")
        if not isinstance(slug, str) or not SLUG_RE.match(slug):
            problems.append(f"slug {slug!r} 只能用小寫英數與底線")
        name = item.get("name")
        if not isinstance(name, str) or not name.strip():
            problems.append("name 不能空白")
        chars = item.get("chars", [])
        if not isinstance(chars, list) or not all(isinstance(c, str) for c in chars):
            problems.append("chars 必須是角色 id 陣列")
            chars = []
        for char_id in chars:
            if char_id == PLAYER_ID:
                problems.append("chars 不可用 player（主角視角不入鏡）")
            elif char_id not in characters:
                problems.append(f"chars 的 {char_id!r} 不在角色表")
        desc = item.get("desc")
        if not isinstance(desc, str) or not desc.strip():
            problems.append("desc 不能空白（一句英文畫面描述）")
        tags = item.get("tags", "")
        if not isinstance(tags, str):
            problems.append("tags 必須是字串")
        if problems:
            issues += [f"{where}：{p}" for p in problems]
            continue
        used.setdefault(scene_id, set()).update(range(start, end + 1))
        prefix = f"cg_{chapter_id}_" if chapter_id else "cg_"
        base = prefix + slug.strip("_")
        cg_id = _unique_id(base, taken_ids)
        if cg_id != base:
            notes.append(f"{where}：id {base} 已存在，改成 {cg_id}")
        taken_ids.add(cg_id)
        first = lines[start - 1]
        suggestion: dict[str, Any] = {
            "suggestion_id": f"s{len(out) + 1}", "status": "pending", "scene_id": scene_id,
            "first_line": start, "last_line": end, "first_text": str(first.get("text") or first.get("prompt") or ""),
            "cg_id": cg_id, "names": {lang: name.strip()}, "chars": list(dict.fromkeys(chars)),
        }
        if scene.get("location_id"):
            suggestion["location_id"] = scene["location_id"]
        if scene.get("time_of_day") in TIMES:
            suggestion["time_of_day"] = scene["time_of_day"]
        suggestion["tags"] = tags.strip()
        suggestion["desc_en"] = desc.strip()
        why = item.get("why")
        if isinstance(why, str) and why.strip():
            suggestion["reason"] = why.strip()
        out.append(suggestion)
    if len(out) > limit:
        notes.append(f"建議 {len(out)} 條，超過上限 {limit}，截掉後面 {len(out) - limit} 條")
        out = out[:limit]
    return Checked(out, issues, notes)


# ---------------------------------------------------------------- 呼叫 LLM


@dataclass
class SuggestResult:
    suggestions: list[dict[str, Any]]
    dropped: list[str]  # 最後一輪仍不合格、被丟掉的條目問題
    notes: list[str]
    rounds: int
    raw: list[str]
    usage: list[dict[str, Any]]
    history: list[list[str]] = field(default_factory=list)


def suggest_chapter(scene_doc: dict[str, Any], cast_doc: dict[str, Any], art: dict[str, Any] | None, llm: LlmFn,
                    existing_ids: set[str], lang: str = "zh-TW", max_repairs: int = 2, hooks: RunHooks | None = None,
                    system_prompt_file: str | Path = SYSTEM_PROMPT_FILE) -> SuggestResult:
    limit = max_per_chapter(art)
    if limit == 0:
        return SuggestResult([], [], ["max_per_chapter 是 0：不建議"], 0, [], [])
    messages = build_messages(scene_doc, cast_doc, art, limit, lang, system_prompt_file)
    raw: list[str] = []
    usage: list[dict[str, Any]] = []
    history: list[list[str]] = []
    last_rounds = max_repairs + 1
    for round_no in range(1, last_rounds + 1):
        try:
            result = call_llm(llm, messages, hooks, round_no)
        except LlmError as exc:
            raise CgSuggestError(f"LLM call failed: {exc}", history[-1] if history else [], raw, history) from exc
        raw.append(result.text)
        usage.append(dict(result.usage))
        try:
            data = parse_response(result.text)
        except AnnotateError as exc:
            checked = Checked([], [str(exc)])
            parsed = False
        else:
            checked = check_suggestions(data, scene_doc, cast_doc, limit, existing_ids, lang)
            parsed = True
        if not checked.issues:
            return SuggestResult(checked.suggestions, [], checked.notes, round_no, raw, usage, history)
        history.append(list(checked.issues))
        if round_no == last_rounds:
            if not parsed:
                raise CgSuggestError(f"still invalid after {max_repairs} repair round(s)", checked.issues, raw, history)
            return SuggestResult(checked.suggestions, checked.issues, checked.notes, round_no, raw, usage, history)
        if hooks:
            hooks.on_event("repair", {"round": round_no, "issues": checked.issues[:5], "count": len(checked.issues)})
        messages = messages + [
            {"role": "assistant", "content": result.text},
            {"role": "user", "content": "上面的輸出有以下問題。請逐條修正，並輸出**完整**的 JSON（包含沒有問題的條目）：\n"
                                        + "\n".join(f"- {issue}" for issue in checked.issues[:40])},
        ]
    raise AssertionError("unreachable")


@dataclass
class DiskResult:
    status: str  # ok | missing | error
    note: str
    doc: dict[str, Any] | None = None


def _scene_path(work: Path, chapter_id: str) -> Path | None:
    for folder in ("scenes", "gold"):
        path = work / folder / f"{chapter_id}.json"
        if path.is_file():
            return path
    return None


def _all_cg_ids(work: Path) -> set[str]:
    ids = set(cg_defs.definitions(work))
    ids |= set(cg_defs.cg_refs(art_gen.load_scene_docs(work)))
    folder = suggestions_dir(work)
    for path in sorted(folder.glob("ch[0-9][0-9][0-9].json")) if folder.is_dir() else []:
        try:
            doc = json.loads(path.read_text(encoding=UTF8))
        except (OSError, ValueError):
            continue
        ids |= {s.get("cg_id") for s in doc.get("suggestions", []) if s.get("status") != "rejected"}
    return {i for i in ids if isinstance(i, str)}


def suggest_chapter_to_disk(config: Any, work: Path, number: int, llm: LlmFn, book_id: str, lang: str = "zh-TW",
                            log: Callable[[str], None] | None = None, hooks: RunHooks | None = None,
                            max_repairs: int = 2) -> DiskResult:
    """跑一章的建議並寫檔。重跑會覆蓋同章還沒處理的建議（已採用的會保留在檔案裡）。"""
    say = log or (lambda text: None)
    chapter_id = f"ch{number:03d}"
    scene_path = _scene_path(work, chapter_id)
    if scene_path is None:
        say(f"{chapter_id}: 還沒有標註，跳過")
        return DiskResult("missing", "還沒有標註")
    scene_doc = json.loads(scene_path.read_text(encoding=UTF8))
    cast_doc = json.loads((work / "cast.json").read_text(encoding=UTF8))
    art = art_gen.load_art(work)
    previous = load_suggestions(work, chapter_id)
    kept = [s for s in (previous or {}).get("suggestions", []) if s.get("status") == "accepted"]
    existing = _all_cg_ids(work) - {s.get("cg_id") for s in (previous or {}).get("suggestions", [])
                                     if s.get("status") == "pending"}
    raw_dir = suggestions_dir(work) / "_raw"

    def save_raw(texts: list[str]) -> None:
        for index, text in enumerate(texts, 1):
            path = config.assert_writable(raw_dir / f"{chapter_id}_r{index}.json")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding=UTF8)

    say(f"{chapter_id}: 請模型挑 CG（{len(scene_doc.get('scenes', []))} 場）…")
    try:
        result = suggest_chapter(scene_doc, cast_doc, art, llm, existing, lang, max_repairs, hooks)
    except CgSuggestError as exc:
        save_raw(exc.raw)
        say(f"{chapter_id}: 失敗：{exc}" + "".join(f"\n  - {i}" for i in exc.issues[:10]))
        return DiskResult("error", str(exc))
    save_raw(result.raw)
    for text in result.notes:
        say(f"{chapter_id}: {text}")
    for text in result.dropped:
        say(f"{chapter_id}: 丟掉不合格的建議：{text}")
    fresh = []
    for index, suggestion in enumerate(result.suggestions, len(kept) + 1):
        fresh.append({**suggestion, "suggestion_id": f"s{index}"})
    doc = {"schema_version": SCHEMA_VERSION, "book_id": book_id, "chapter_id": chapter_id,
           "created": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
           "suggestions": kept + fresh}
    save_suggestions(config, work, doc)
    note = f"{len(fresh)} 條建議" + (f"（丟掉 {len(result.dropped)} 項問題）" if result.dropped else "")
    say(f"{chapter_id}: {note}")
    return DiskResult("ok", note, doc)


# ---------------------------------------------------------------- 採用／略過


EDITABLE = ("cg_id", "name", "tags", "desc_en")


def _find(doc: dict[str, Any] | None, suggestion_id: str) -> dict[str, Any]:
    for suggestion in (doc or {}).get("suggestions", []):
        if suggestion.get("suggestion_id") == suggestion_id:
            return suggestion
    raise CgSuggestError(f"找不到建議：{suggestion_id}")


def accept_suggestion(config: Any, studio: Any, book_id: str, number: int, suggestion_id: str,
                      overrides: dict[str, Any] | None = None, lang: str = "zh-TW") -> dict[str, Any]:
    """採用一條建議：寫場景的 ``cg``、寫（或沿用）``cg.json`` 的定義、狀態改 accepted。

    ``overrides`` 可以改 ``cg_id``、``name``、``tags``、``desc_en``。場景改過（第一行文字對不上）、
    範圍超出、或範圍內已有別的 ``cg`` → :class:`CgSuggestError`，什麼都不寫。
    """
    work = studio.work(book_id)
    chapter_id = f"ch{number:03d}"
    doc = load_suggestions(work, chapter_id)
    suggestion = _find(doc, suggestion_id)
    if suggestion.get("status") != "pending":
        raise CgSuggestError(f"這條建議已經是 {suggestion.get('status')}")
    overrides = {k: v for k, v in (overrides or {}).items() if k in EDITABLE and isinstance(v, str)}
    cg_id = overrides.get("cg_id", suggestion["cg_id"]).strip()
    if not cg_defs.CG_ID_RE.match(cg_id):
        raise CgSuggestError("CG id 必須是 cg_ 開頭、只用小寫英數與底線")
    scene_path = _scene_path(work, chapter_id)
    if scene_path is None:
        raise CgSuggestError(f"{chapter_id} 沒有場景檔")
    scene_doc = json.loads(scene_path.read_text(encoding=UTF8))
    scene = next((s for s in scene_doc.get("scenes", []) if s.get("scene_id") == suggestion["scene_id"]), None)
    if scene is None:
        raise CgSuggestError(f"場景 {suggestion['scene_id']} 已經不存在；請重新建議")
    lines = scene.get("lines", [])
    start, end = suggestion["first_line"], suggestion["last_line"]
    if end > len(lines):
        raise CgSuggestError("場景行數變了，範圍超出；請重新建議")
    first = lines[start - 1]
    if str(first.get("text") or first.get("prompt") or "") != suggestion.get("first_text", ""):
        raise CgSuggestError("場景改過了（第一行文字對不上）；請重新建議")
    span = lines[start - 1 : end]
    clash = [start + i for i, line in enumerate(span) if isinstance(line.get("cg"), str) and line["cg"] != cg_id]
    if clash:
        raise CgSuggestError(f"第 {', '.join(map(str, clash))} 行已經有別的 CG；不覆蓋人工設定")

    cg_doc = cg_defs.load_cg(work, book_id)
    cgs = cg_doc.setdefault("cgs", {})
    if cg_id not in cgs:
        name = overrides.get("name", "").strip() or cg_defs.display_name(cg_id, suggestion, lang)
        entry: dict[str, Any] = {"names": {**suggestion["names"], lang: name}, "chars": list(suggestion.get("chars") or [])}
        for key in ("location_id", "time_of_day"):
            if suggestion.get(key):
                entry[key] = suggestion[key]
        tags = overrides.get("tags", suggestion.get("tags", "")).strip()
        if tags:
            entry["tags"] = tags
        entry["desc_en"] = overrides.get("desc_en", suggestion["desc_en"]).strip()
        if not entry["desc_en"]:
            raise CgSuggestError("desc_en 不能空白")
        entry["origin"] = "llm_suggest"
        entry["chapter_id"] = chapter_id
        cgs[cg_id] = entry
        problems = cg_defs.validate_doc(cg_doc)
        if problems:
            raise CgSuggestError("CG 設定格式不對：" + "；".join(problems[:3]))
    for line in span:
        if line.get("type") in TEXT_LINES:
            line["cg"] = cg_id
    checked = studio.check_scenes(book_id, number, scene_doc)
    errors = [i for i in checked["issues"] if i["level"] == "error"]
    if errors:
        raise CgSuggestError("寫入後場景不合格：" + "；".join(i["message"] for i in errors[:3]))
    cg_defs.save_cg(config, work, cg_doc)
    studio.save_scenes(book_id, number, scene_doc)
    suggestion["status"] = "accepted"
    suggestion["cg_id"] = cg_id
    save_suggestions(config, work, doc)
    return suggestion


def reject_suggestion(config: Any, work: Path, chapter_id: str, suggestion_id: str) -> dict[str, Any]:
    doc = load_suggestions(work, chapter_id)
    suggestion = _find(doc, suggestion_id)
    if suggestion.get("status") != "pending":
        raise CgSuggestError(f"這條建議已經是 {suggestion.get('status')}")
    suggestion["status"] = "rejected"
    save_suggestions(config, work, doc)
    return suggestion
