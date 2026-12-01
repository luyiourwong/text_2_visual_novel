"""漫畫組版後處理：限定色碼表（Palette）與程序化漫畫網點（Screentone）。

色表預設集中在 ``config/comic_palettes.json``，隨時可自行修改增減（依 mtime 自動重載）。
在 ``t2c`` 組版把單格裁切縮放到最終頁面像素尺寸之後、疊上對話框與狀聲詞之前套用，
避免網點經縮放產生摩爾紋，且調參數只需重新組版（不破壞原圖、不重跑 ComfyUI）。
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageFilter

REPO_ROOT = Path(__file__).resolve().parents[1]
PALETTES_FILE = REPO_ROOT / "config" / "comic_palettes.json"

FINISH_MODES = ("off", "screentone", "palette")
TONE_STYLES = ("dots", "hatch", "crosshatch", "bayer", "flat")
_HEX_RE = re.compile(r"^#?([0-9a-fA-F]{6})$")

_BAYER4 = (
    np.array(
        [
            [0, 8, 2, 10],
            [12, 4, 14, 6],
            [3, 11, 1, 9],
            [15, 7, 13, 5],
        ],
        dtype=np.float32,
    )
    / 16.0
    - 0.5
)

_PALETTE_CACHE: dict[str, Any] = {"path": None, "mtime": None, "data": {}}


def parse_hex_color(raw: Any, default: str = "#141414") -> str:
    """正規化單一 Hex 色碼為 ``#RRGGBB``；不合法則丟 ValueError。"""
    text = str(raw or "").strip()
    if not text:
        return default
    m = _HEX_RE.match(text)
    if not m:
        raise ValueError("色碼必須是 6 位十六進位（例如 #141414），收到：%r" % (raw,))
    return "#" + m.group(1).upper()


def hex_to_rgb(code: str) -> tuple[int, int, int]:
    clean = parse_hex_color(code)[1:]
    return int(clean[0:2], 16), int(clean[2:4], 16), int(clean[4:6], 16)


def parse_hex_list(raw: Any) -> list[str]:
    """把逗號／空白／換行分隔的色碼字串或陣列正規化成去重後的 ``['#RRGGBB', ...]``。"""
    if raw is None:
        return []
    if isinstance(raw, str):
        parts = [p.strip() for p in re.split(r"[\s,，;；\n]+", raw) if p.strip()]
    elif isinstance(raw, list):
        parts = [str(p).strip() for p in raw if str(p).strip()]
    else:
        raise ValueError("colors 要是色碼字串或陣列")
    out: list[str] = []
    for item in parts:
        code = parse_hex_color(item)
        if code not in out:
            out.append(code)
    return out


def default_finish() -> dict[str, Any]:
    return {
        "mode": "off",
        "preset": "",
        "tone_style": "dots",
        "tone_cell": 4.5,
        "tone_angle": 45.0,
        "black_cut": 0.18,
        "white_cut": 0.86,
        "ink_color": "#141414",
        "paper_color": "#FFFFFF",
        "colors": ["#141414", "#555555", "#B8B8B8", "#FFFFFF"],
        "dither": 0.05,
        "blend": 1.0,
    }


def _clamp_float(val: Any, lo: float, hi: float, fallback: float, label: str) -> float:
    if val in (None, ""):
        return fallback
    if isinstance(val, bool):
        raise ValueError("%s 要是數字：%r" % (label, val))
    try:
        num = float(val)
    except (TypeError, ValueError) as exc:
        raise ValueError("%s 要是數字：%r" % (label, val)) from exc
    if not math.isfinite(num):
        raise ValueError("%s 要是有限數字：%r" % (label, val))
    return max(lo, min(hi, num))


def normalize_finish(raw: Any) -> dict[str, Any]:
    """驗證並補齊漫畫組版後處理設定。"""
    base = default_finish()
    if not raw:
        return base
    if not isinstance(raw, dict):
        raise ValueError("finish 要是物件")
    mode = str(raw.get("mode") or "off").strip().lower()
    if mode not in FINISH_MODES:
        raise ValueError("finish.mode 只能是 %s（收到 %r）" % ("、".join(FINISH_MODES), raw.get("mode")))
    tone_style = str(raw.get("tone_style") or base["tone_style"]).strip().lower()
    if tone_style not in TONE_STYLES:
        raise ValueError("finish.tone_style 只能是 %s（收到 %r）" % ("、".join(TONE_STYLES), raw.get("tone_style")))
    black_cut = _clamp_float(raw.get("black_cut"), 0.0, 0.7, base["black_cut"], "black_cut")
    white_cut = _clamp_float(raw.get("white_cut"), 0.3, 1.0, base["white_cut"], "white_cut")
    if white_cut <= black_cut + 0.05:
        white_cut = min(1.0, black_cut + 0.1)
    colors = parse_hex_list(raw.get("colors")) if "colors" in raw else list(base["colors"])
    if mode == "palette" and len(colors) < 2:
        raise ValueError("限定色碼模式至少需要 2 個色碼")
    return {
        "mode": mode,
        "preset": str(raw.get("preset") or "").strip(),
        "tone_style": tone_style,
        "tone_cell": _clamp_float(raw.get("tone_cell"), 2.0, 16.0, base["tone_cell"], "tone_cell"),
        "tone_angle": _clamp_float(raw.get("tone_angle"), 0.0, 90.0, base["tone_angle"], "tone_angle"),
        "black_cut": black_cut,
        "white_cut": white_cut,
        "ink_color": parse_hex_color(raw.get("ink_color"), base["ink_color"]),
        "paper_color": parse_hex_color(raw.get("paper_color"), base["paper_color"]),
        "colors": colors or list(base["colors"]),
        "dither": _clamp_float(raw.get("dither"), 0.0, 0.25, base["dither"], "dither"),
        "blend": _clamp_float(raw.get("blend"), 0.0, 1.0, base["blend"], "blend"),
    }


def load_palettes(path: Path | None = None) -> dict[str, dict[str, Any]]:
    """讀取 ``config/comic_palettes.json``（依 mtime 快取）；使用者改檔立即生效。"""
    target = Path(path) if path else PALETTES_FILE
    if not target.is_file():
        return {}
    mtime = target.stat().st_mtime
    if _PALETTE_CACHE["path"] == str(target) and _PALETTE_CACHE["mtime"] == mtime:
        return dict(_PALETTE_CACHE["data"])
    try:
        doc = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    raw_palettes = doc.get("palettes") if isinstance(doc, dict) else None
    if not isinstance(raw_palettes, dict):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for key, item in raw_palettes.items():
        if not isinstance(item, dict):
            continue
        try:
            norm = normalize_finish(item)
        except ValueError:
            continue
        out[str(key)] = {
            **norm,
            "id": str(key),
            "name": str(item.get("name") or key),
            "description": str(item.get("description") or ""),
        }
    _PALETTE_CACHE.update(path=str(target), mtime=mtime, data=out)
    return dict(out)


def _bayer_tile(h: int, w: int) -> np.ndarray:
    return np.tile(_BAYER4, (h // 4 + 1, w // 4 + 1))[:h, :w]


def _extract_lineart(lum: np.ndarray) -> np.ndarray:
    """用局部暗度對比（DoG）偵測細墨線，回傳 0..1 的線條墨度，避免純白門檻吃掉細五官線條。"""
    lum_u8 = np.clip(np.rint(lum * 255.0), 0, 255).astype(np.uint8)
    blurred = Image.fromarray(lum_u8, mode="L").filter(ImageFilter.GaussianBlur(radius=2.2))
    local_bg = np.asarray(blurred, dtype=np.float32) / 255.0
    diff = local_bg - lum
    return np.clip((diff - 0.045) / 0.14, 0.0, 1.0)


def _apply_screentone(rgb: np.ndarray, spec: dict[str, Any]) -> np.ndarray:
    h, w, _ = rgb.shape
    lum = (rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114).astype(np.float32)
    ink = np.array(hex_to_rgb(spec["ink_color"]), dtype=np.float32) / 255.0
    paper = np.array(hex_to_rgb(spec["paper_color"]), dtype=np.float32) / 255.0
    black_cut = float(spec["black_cut"])
    white_cut = float(spec["white_cut"])
    style = spec["tone_style"]

    # 中間灰階正規化到 [0, 1]（0＝最暗、1＝最亮）
    span = max(0.05, white_cut - black_cut)
    t = np.clip((lum - black_cut) / span, 0.0, 1.0)

    if style == "flat":
        mask = t  # 連續灰階映射到 ink..paper
    elif style == "bayer":
        bayer = _bayer_tile(h, w) * 0.95 + 0.5
        mask = (t > bayer).astype(np.float32)
    else:
        cell = max(2.0, float(spec["tone_cell"]))
        rad = math.radians(float(spec["tone_angle"]))
        cos_a, sin_a = math.cos(rad), math.sin(rad)
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        u = (xx * cos_a + yy * sin_a) / cell
        v = (-xx * sin_a + yy * cos_a) / cell
        if style == "hatch":
            # 抗鋸齒平行排線：距離線中心越近越容易塗墨
            dist = np.abs((u - np.floor(u)) - 0.5) * 2.0  # 0..1
            aa = max(0.08, 1.2 / cell)
            mask = np.clip((dist - (1.0 - t)) / aa + 0.5, 0.0, 1.0).astype(np.float32)
        elif style == "crosshatch":
            # 抗鋸齒交叉排線（借鏡 aibrushmanga）：亮灰單向排線，暗部（t < 0.55）疊加垂直 90° 第二層
            aa = max(0.08, 1.2 / cell)
            dist_u = np.abs((u - np.floor(u)) - 0.5) * 2.0
            m1 = np.clip((dist_u - (1.0 - t)) / aa + 0.5, 0.0, 1.0)
            dist_v = np.abs((v - np.floor(v)) - 0.5) * 2.0
            t_dark = np.clip(t / 0.55, 0.0, 1.0)
            m2 = np.clip((dist_v - (1.0 - t_dark)) / aa + 0.5, 0.0, 1.0)
            mask = np.minimum(m1, m2).astype(np.float32)
        else:
            # 抗鋸齒 45° 圓點網點：越暗圓點半徑越大，邊緣平滑不鋸齒
            du = (u - np.floor(u)) - 0.5
            dv = (v - np.floor(v)) - 0.5
            r = np.sqrt(du * du + dv * dv)
            r_thresh = np.sqrt(np.clip(1.0 - t, 0.0, 1.0)) * 0.56
            aa = max(0.08, 0.85 / cell)
            mask = np.clip((r - r_thresh) / aa + 0.5, 0.0, 1.0).astype(np.float32)

    # 實黑與純白保護區，再把偵測到的細墨線壓回最上層（不被純白門檻吃掉，也不被網點打碎）
    tone_mask = np.where(lum <= black_cut, 0.0, np.where(lum >= white_cut, 1.0, mask)).astype(np.float32)
    if style != "bayer":
        line_ink = _extract_lineart(lum)
        tone_mask = tone_mask * (1.0 - line_ink)
    return ink * (1.0 - tone_mask[..., None]) + paper * tone_mask[..., None]


def _apply_palette(rgb: np.ndarray, spec: dict[str, Any]) -> np.ndarray:
    h, w, _ = rgb.shape
    dither = float(spec["dither"])
    if dither > 0:
        c = np.clip(rgb + _bayer_tile(h, w)[..., None] * dither, 0.0, 1.0)
    else:
        c = rgb
    pal = np.array([hex_to_rgb(code) for code in spec["colors"]], dtype=np.float32) / 255.0  # (K, 3)
    weights = np.array([0.299, 0.587, 0.114], dtype=np.float32)
    # 分塊計算距離避免高解析度下佔過多暫存記憶體
    flat = c.reshape(-1, 3)
    out = np.empty_like(flat)
    chunk = 65536
    for start in range(0, flat.shape[0], chunk):
        part = flat[start : start + chunk]  # (N, 3)
        diff = part[:, None, :] - pal[None, :, :]  # (N, K, 3)
        dist = np.sum(diff * diff * weights, axis=2)  # (N, K)
        idx = np.argmin(dist, axis=1)
        out[start : start + chunk] = pal[idx]
    return out.reshape(h, w, 3)


def apply_finish(image: Image.Image, raw_spec: dict[str, Any] | None) -> Image.Image:
    """把限定色碼或漫畫網點套到單張圖上；``mode == 'off'`` 時原樣回傳。"""
    spec = normalize_finish(raw_spec)
    if spec["mode"] == "off":
        return image
    blend = float(spec["blend"])
    if blend <= 0.0:
        return image
    orig_mode = image.mode
    rgb_img = image.convert("RGB")
    src = np.asarray(rgb_img, dtype=np.float32) / 255.0
    mapped = _apply_screentone(src, spec) if spec["mode"] == "screentone" else _apply_palette(src, spec)
    if blend < 1.0:
        mapped = src * (1.0 - blend) + mapped * blend
    out_u8 = np.clip(np.rint(mapped * 255.0), 0, 255).astype(np.uint8)
    result = Image.fromarray(out_u8, mode="RGB")
    return result.convert(orig_mode) if orig_mode in ("L", "RGBA") else result
