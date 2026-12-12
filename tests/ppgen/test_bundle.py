import zipfile

from ppgen import proto  # noqa: F401
import presentation_pb2

from ppgen.bundle import Bundle, read_bundle, write_bundle
from ppgen.save import _url_to_arc, referenced_urls


def test_read_template_bundle(template_bundle):
    assert template_bundle.pro_name.endswith(".pro")
    assert "/" not in template_bundle.pro_name
    p = presentation_pb2.Presentation()
    p.ParseFromString(template_bundle.pro_bytes)
    assert len(p.cues) >= 2
    assert all(isinstance(v, bytes) and v for v in template_bundle.media.values())
    # 번들 안 미디어는 모두 .pro가 file:// URL로 가리키는 경로에 있음
    wanted = {_url_to_arc(u) for u in referenced_urls(p)} - {None}
    for arc in template_bundle.media:
        assert arc in wanted or ("/" + arc.lstrip("/")) in wanted


def test_write_then_read_roundtrip(template_bundle, tmp_path):
    out = tmp_path / "rt.probundle"
    write_bundle(out, template_bundle)
    with zipfile.ZipFile(out) as z:
        assert z.testzip() is None
        names = z.namelist()
    assert names[-1].endswith(".pro"), "media first, .pro last"
    again = read_bundle(out)
    assert again.pro_name == template_bundle.pro_name
    assert again.pro_bytes == template_bundle.pro_bytes
    assert again.media == template_bundle.media


def test_small_bundle_roundtrip(tmp_path):
    b = Bundle(pro_name="테스트.pro", pro_bytes=b"\x0a\x00", media={"/a/b/그림.png": b"x" * 10})
    write_bundle(tmp_path / "s.probundle", b)
    assert read_bundle(tmp_path / "s.probundle") == b
