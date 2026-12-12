import pytest

from ppgen import proto  # noqa: F401
import presentation_pb2

from ppgen.bundle import read_bundle
from ppgen.save import _url_to_arc, referenced_urls, save_output

NAME = "설교본문"


def test_save_bundle_and_pro(built, template_bundle, tmp_path):
    paths = save_output(built, template_bundle, tmp_path, NAME, "both")
    names = sorted(p.name for p in paths)
    assert names == [f"{NAME}.pro", f"{NAME}.probundle"]
    b = read_bundle(tmp_path / f"{NAME}.probundle")
    assert b.pro_name == f"{NAME}.pro"
    p = presentation_pb2.Presentation()
    p.ParseFromString(b.pro_bytes)
    assert len(p.cues) == len(built.presentation.cues)
    # 쓰인 미디어(견본에 있던 것)는 모두 들어가고, 견본에 없던 것은 들어가지 않음
    wanted = {_url_to_arc(u) for u in referenced_urls(p)} - {None}
    used = {arc for arc in template_bundle.media if arc in wanted or ("/" + arc.lstrip("/")) in wanted}
    assert used, "배경 이미지 같은 견본 미디어가 쓰여야 함"
    assert set(b.media) == used
    assert all(b.media[a] == template_bundle.media[a] for a in used)
    p2 = presentation_pb2.Presentation()
    p2.ParseFromString((tmp_path / f"{NAME}.pro").read_bytes())
    assert p2.uuid.string == p.uuid.string


def test_bundle_only_by_default(built, template_bundle, tmp_path):
    paths = save_output(built, template_bundle, tmp_path, "a:b")
    assert [p.name for p in paths] == ["a_b.probundle"]


def test_bad_format(built, template_bundle, tmp_path):
    with pytest.raises(ValueError):
        save_output(built, template_bundle, tmp_path, "x", "pptx")
