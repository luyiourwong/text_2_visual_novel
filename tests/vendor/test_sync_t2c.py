"""tools/sync_t2c.py：版本號、檔案清單、檔案內容都只取自同一個 commit。

2026-12-01 同步時 text2comics 有未提交的 1.22.0：VENDORED.md 標成 1.22.0、
__init__.py 卻是 1.21.0，還混進一個 commit 裡沒有的 modelhub.py。
"""
import importlib.util
import shutil
import subprocess
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parents[2] / "tools" / "sync_t2c.py"

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="需要 git")


def _load():
    spec = importlib.util.spec_from_file_location("sync_t2c_under_test", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com",
                    "-c", "core.autocrlf=false", *args], check=True, capture_output=True)


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def _make_source(tmp_path):
    src = tmp_path / "text2comics"
    _write(src / "t2c" / "__init__.py", '"""測試用的 t2c。"""\n__version__ = "1.0.0"\n')
    _write(src / "t2c" / "core.py", '"""核心模組。"""\n')
    _write(src / "t2c" / "data" / "pages.json", "{}\n")
    _write(src / "t2c_extra" / "__init__.py", '"""選用模組。"""\n')
    _write(src / "t2c_extra" / "face_detect.py", '"""臉框偵測。"""\n')
    _write(src / "config.example.json", "{}\n")
    _write(src / "LICENSE", "MIT\n")
    _git(src, "init", "-q")
    _git(src, "add", "-A")
    _git(src, "commit", "-q", "-m", "1.0.0")
    return src


@pytest.fixture()
def tool(tmp_path, monkeypatch):
    module = _load()
    dest = tmp_path / "vendor_t2c"
    monkeypatch.setattr(module, "DEST", dest)
    monkeypatch.setattr(module, "VENDORED_MD", dest / "VENDORED.md")
    return module


def test_uncommitted_version_and_untracked_file_are_not_synced(tool, tmp_path):
    src = _make_source(tmp_path)
    # 工作區：版本號改了但沒提交，另外多一個未追蹤的新檔
    _write(src / "t2c" / "__init__.py", '"""測試用的 t2c。"""\n__version__ = "2.0.0"\n')
    _write(src / "t2c" / "modelhub.py", '"""還沒提交的新模組。"""\n')

    assert tool.main(["--src", str(src), "--no-check"]) == 0

    dest = tool.DEST
    assert b'"1.0.0"' in (dest / "__init__.py").read_bytes()
    assert not (dest / "modelhub.py").exists()
    md = (dest / "VENDORED.md").read_text(encoding="utf-8")
    assert "- 套件版本：`1.0.0`" in md
    assert "2.0.0" not in md
    assert "modelhub" not in md
    assert "有未提交的修改" in md
    assert (dest / "data" / "pages.json").is_file()
    assert (dest / "extra" / "face_detect.py").is_file()
    # 再跑 --check 必須零漂移
    assert tool.main(["--src", str(src), "--check"]) == 0


def test_plan_comes_from_commit_tree(tool, tmp_path):
    src = _make_source(tmp_path)
    _write(src / "t2c" / "modelhub.py", '"""未追蹤。"""\n')
    head = tool._git(src, "rev-parse", "HEAD")
    plan = tool.source_plan(src, head)
    assert "modelhub.py" not in plan
    assert plan["data/pages.json"] == "t2c/data/pages.json"
    assert plan["default_config.json"] == "config.example.json"


def test_file_missing_from_commit_stops_instead_of_reading_worktree(tool, tmp_path):
    src = _make_source(tmp_path)
    head = tool._git(src, "rev-parse", "HEAD")
    _write(src / "t2c" / "modelhub.py", '"""未追蹤。"""\n')
    with pytest.raises(SystemExit) as caught:
        tool._content(src, head, "t2c/modelhub.py")
    assert "t2c/modelhub.py 不在 commit %s（還沒提交？）" % head[:12] in str(caught.value)


def test_copy_file_not_committed_stops(tool, tmp_path):
    src = _make_source(tmp_path)
    _git(src, "rm", "-q", "--cached", "t2c_extra/face_detect.py")
    _git(src, "commit", "-q", "-m", "untrack face_detect")
    assert (src / "t2c_extra" / "face_detect.py").is_file()  # 工作區還在
    with pytest.raises(SystemExit) as caught:
        tool.main(["--src", str(src), "--no-check"])
    assert "t2c_extra/face_detect.py 不在 commit" in str(caught.value)
    assert not (tool.DEST / "extra" / "face_detect.py").exists()
