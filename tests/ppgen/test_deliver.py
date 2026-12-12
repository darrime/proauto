from datetime import datetime
from pathlib import Path

import pytest

from ppgen.deliver import DeliverError, DeliverResult, OpenError, deliver, open_in_propresenter


def _make(path: Path, data: bytes = b"bundle") -> Path:
    path.write_bytes(data)
    return path


def test_deliver_copies_into_dest(tmp_path):
    src = _make(tmp_path / "설교본문.probundle", b"new")
    share = tmp_path / "share"
    share.mkdir()
    res = deliver(src, share)
    assert isinstance(res, DeliverResult)
    assert res.dest == share / src.name
    assert res.dest.read_bytes() == b"new"
    assert res.backup is None
    assert src.exists()  # copy, not move


def test_deliver_backs_up_existing_with_timestamp(tmp_path):
    src = _make(tmp_path / "설교본문.probundle", b"new")
    share = tmp_path / "share"
    share.mkdir()
    _make(share / src.name, b"old")
    res = deliver(src, share, now=datetime(2026, 12, 13, 9, 5, 7))
    assert res.backup == share / "_백업" / "설교본문_261213-090507.probundle"
    assert res.backup.read_bytes() == b"old"
    assert res.dest.read_bytes() == b"new"


def test_deliver_backup_name_collision_gets_suffix(tmp_path):
    src = _make(tmp_path / "a.probundle", b"new")
    share = tmp_path / "share"
    (share / "_백업").mkdir(parents=True)
    _make(share / "a.probundle", b"old")
    _make(share / "_백업" / "a_261213-090507.probundle", b"older")
    res = deliver(src, share, now=datetime(2026, 12, 13, 9, 5, 7))
    assert res.backup == share / "_백업" / "a_261213-090507-2.probundle"
    assert (share / "_백업" / "a_261213-090507.probundle").read_bytes() == b"older"


def test_deliver_without_backup_overwrites(tmp_path):
    src = _make(tmp_path / "a.probundle", b"new")
    share = tmp_path / "share"
    share.mkdir()
    _make(share / "a.probundle", b"old")
    res = deliver(src, share, backup=False)
    assert res.backup is None
    assert res.dest.read_bytes() == b"new"
    assert not (share / "_백업").exists()


def test_deliver_missing_share_raises_korean_hint(tmp_path):
    src = _make(tmp_path / "a.probundle")
    with pytest.raises(DeliverError) as e:
        deliver(src, tmp_path / "없는폴더")
    assert "공유폴더" in str(e.value)
    assert "연결" in str(e.value)


def test_deliver_missing_source_raises(tmp_path):
    share = tmp_path / "share"
    share.mkdir()
    with pytest.raises(DeliverError):
        deliver(tmp_path / "nope.probundle", share)


def test_open_on_mac_uses_open_a_propresenter(tmp_path):
    f = _make(tmp_path / "a.probundle")
    calls = []
    open_in_propresenter(f, system="Darwin", runner=lambda args: calls.append(args))
    assert calls == [["open", "-a", "ProPresenter", str(f)]]


def test_open_on_windows_uses_startfile(tmp_path):
    f = _make(tmp_path / "a.probundle")
    calls = []
    open_in_propresenter(f, system="Windows", startfile=lambda p: calls.append(p))
    assert calls == [str(f)]


def test_open_on_other_os_raises(tmp_path):
    f = _make(tmp_path / "a.probundle")
    with pytest.raises(OpenError) as e:
        open_in_propresenter(f, system="Linux")
    assert "가져오기" in str(e.value)


def test_open_missing_file_raises(tmp_path):
    with pytest.raises(OpenError):
        open_in_propresenter(tmp_path / "nope.probundle", system="Darwin", runner=lambda a: None)
