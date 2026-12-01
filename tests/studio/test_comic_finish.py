"""漫畫組版後處理（限定色碼表與程序化網點）單元與整合測試。"""
from __future__ import annotations

import numpy as np
import pytest
from PIL import Image

from t2vn import comic, comic_finish


def _gradient_image(w: int = 128, h: int = 64) -> Image.Image:
    x = np.linspace(0, 255, w, dtype=np.uint8)
    r = np.tile(x, (h, 1))
    g = np.tile(x[::-1], (h, 1))
    b = np.full((h, w), 128, dtype=np.uint8)
    return Image.fromarray(np.stack([r, g, b], axis=-1), mode="RGB")


def test_load_palettes_contains_mainstream_comic_styles():
    palettes = comic_finish.load_palettes()
    for key in ("jp_bw_manga", "jp_warm_manga", "jp_gray_4", "duotone_crimson", "american_vintage", "ligne_claire", "ukiyoe_woodblock"):
        assert key in palettes
        assert palettes[key]["name"]
        assert len(palettes[key]["colors"]) >= 2


def test_apply_finish_palette_strictly_locks_colors():
    img = _gradient_image()
    colors = ["#141414", "#B8292F", "#FAF6EE"]
    out = comic_finish.apply_finish(img, {"mode": "palette", "colors": colors, "dither": 0.05, "blend": 1.0})
    allowed = {comic_finish.hex_to_rgb(c) for c in colors}
    pixels = {tuple(int(v) for v in row) for row in np.asarray(out).reshape(-1, 3)}
    assert pixels.issubset(allowed)
    assert len(pixels) >= 2


@pytest.mark.parametrize("style", ["dots", "hatch", "crosshatch", "bayer", "flat"])
def test_apply_finish_screentone_styles_and_cuts(style):
    img = _gradient_image(128, 64)
    spec = {
        "mode": "screentone",
        "tone_style": style,
        "tone_cell": 4.5,
        "tone_angle": 45,
        "black_cut": 0.15,
        "white_cut": 0.85,
        "ink_color": "#141414",
        "paper_color": "#F7F1E3",
        "blend": 1.0,
    }
    out = comic_finish.apply_finish(img, spec)
    assert out.size == img.size
    if style == "bayer":
        allowed = {comic_finish.hex_to_rgb("#141414"), comic_finish.hex_to_rgb("#F7F1E3")}
        pixels = {tuple(int(v) for v in row) for row in np.asarray(out).reshape(-1, 3)}
        assert pixels.issubset(allowed)


def test_screentone_preserves_thin_grey_lineart_above_white_cut():
    """細灰線條（lum ~0.74）在亮背景（0.95）上，即使 white_cut=0.70 也不應被洗白消失。"""
    arr = np.full((64, 64, 3), 245, dtype=np.uint8)
    arr[32, 10:54, :] = 188  # lum ≈ 0.737 > white_cut=0.70
    img = Image.fromarray(arr, mode="RGB")
    out = comic_finish.apply_finish(img, {
        "mode": "screentone", "tone_style": "dots", "tone_cell": 3.0,
        "black_cut": 0.22, "white_cut": 0.70, "ink_color": "#141414", "paper_color": "#FFFFFF", "blend": 1.0,
    })
    out_arr = np.asarray(out)
    # 背景保持純白、細線必須明顯暗於背景（保留下來）
    assert int(out_arr[5, 5, 0]) == 255
    assert int(out_arr[32, 32, 0]) < 150


def test_normalize_finish_rejects_bad_hex_and_single_color():
    with pytest.raises(ValueError, match="十六進位"):
        comic_finish.normalize_finish({"mode": "palette", "colors": ["#ZZZZZZ", "#FFFFFF"]})
    with pytest.raises(ValueError, match="至少需要 2 個色碼"):
        comic_finish.normalize_finish({"mode": "palette", "colors": ["#141414"]})


def test_comic_settings_saves_finish_without_losing_lettering(tmp_path):
    from tests.config.test_config import make

    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()
    config, _ = make(cfg_dir)
    demo_dir = config.works_dir / "demo"
    demo_dir.mkdir(parents=True, exist_ok=True)
    (demo_dir / "book.json").write_text('{"book_id": "demo", "lang": "zh-TW"}\n', encoding="utf-8")
    comic.create_project("demo", "p1", "測試漫", config=config)
    comic.save_settings("demo", "p1", {"dialogue_pt": 10.5}, config)
    saved = comic.save_settings(
        "demo", "p1", None, config,
        finish={"mode": "screentone", "preset": "jp_bw_manga", "tone_style": "dots", "tone_cell": 5.0},
    )
    assert saved["lettering"]["dialogue_pt"] == 10.5
    assert saved["finish"]["mode"] == "screentone"
    assert saved["finish"]["tone_cell"] == 5.0
    assert "jp_bw_manga" in saved["finish_palettes"]
