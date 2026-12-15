"""move_to_trash works on every platform (it raised on Windows, which broke
Remove and Revert in the library)."""

from __future__ import annotations

import sys

import pytest

from diagrammer.io import trash


@pytest.fixture
def private_trash(tmp_path, monkeypatch):
    """Keep the test out of the developer's own Trash where we can: the
    Finder-style folder on macOS, the XDG one on Linux. Windows has only the
    real Recycle Bin; the test empties what it put there."""
    if sys.platform == "darwin":
        monkeypatch.setattr(trash, "trash_dir", lambda: tmp_path / "Trash")
    else:
        monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    return tmp_path


def test_a_file_goes_to_the_trash_and_can_be_found_there(private_trash):
    src = private_trash / "lib" / "cap.svg"
    src.parent.mkdir()
    src.write_text("<svg/>", encoding="utf-8")
    landed = trash.move_to_trash(src)
    try:
        assert not src.exists()
        assert landed is not None and landed.exists()
        assert landed.read_text(encoding="utf-8") == "<svg/>"
    finally:
        if landed is not None and landed.exists() and sys.platform == "win32":
            landed.unlink()


def test_a_missing_file_is_not_an_error(tmp_path):
    assert trash.move_to_trash(tmp_path / "gone.svg") is None
