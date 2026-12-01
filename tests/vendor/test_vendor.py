import hashlib
import re
from pathlib import Path

import pytest

VENDOR = Path(__file__).resolve().parents[2] / "vendor"


def _top_files(root):
    """vendor/<name>/ 第一層的檔案（不含 VENDORED.md、__pycache__ 與子資料夾）。"""
    return sorted(p.name for p in root.iterdir() if p.is_file() and p.name != "VENDORED.md")


# t2c 的檔數跟著 sync_t2c 變（1.16 起多了 finish／effects／tagcomplete），不寫死：表上的檔＝資料夾裡的檔。
@pytest.mark.parametrize("name,count", [("novel_studio", 5), ("ruxi", 6), ("t2c", None)])
def test_hashes_match_vendored_md(name, count):
    root = VENDOR / name
    table = (root / "VENDORED.md").read_text(encoding="utf-8")
    pairs = re.findall(r"\| `([a-zA-Z_.-]+)` \|[^|]*\| `([0-9a-f]{64})` \|", table)
    if count is None:
        assert sorted(name for name, _ in pairs) == _top_files(root)
    else:
        assert len(pairs) == count
    for file_name, digest in pairs:
        assert hashlib.sha256((root / file_name).read_bytes()).hexdigest() == digest, file_name


def test_modules_import():
    import vendor.novel_studio.comfy  # noqa: F401
    import vendor.novel_studio.importer  # noqa: F401
    import vendor.novel_studio.lang  # noqa: F401
    import vendor.novel_studio.providers  # noqa: F401
    import vendor.ruxi.build_html  # noqa: F401
    import vendor.ruxi.walk_script  # noqa: F401
