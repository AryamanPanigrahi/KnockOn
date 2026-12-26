"""M0 checks: the environment works and the downloader is safe to rerun."""

import pytest

from railsim.download import fetch


def test_libraries_import():
    import matplotlib  # noqa: F401
    import pandas  # noqa: F401


def test_fetch_downloads_once(tmp_path):
    source = tmp_path / "source.json"
    source.write_bytes(b"[1, 2]")
    dest = tmp_path / "raw" / "copy.json"

    assert fetch(source.as_uri(), dest, 6) is True
    assert dest.read_bytes() == b"[1, 2]"
    assert fetch(source.as_uri(), dest, 6) is False


def test_fetch_rejects_wrong_size(tmp_path):
    source = tmp_path / "source.json"
    source.write_bytes(b"[1, 2]")
    dest = tmp_path / "copy.json"

    with pytest.raises(RuntimeError):
        fetch(source.as_uri(), dest, 999)
    assert list(tmp_path.iterdir()) == [source]
