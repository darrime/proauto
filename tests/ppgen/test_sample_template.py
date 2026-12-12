"""합성 견본(ppgen.sample_template) 시험. 교회 견본 유무와 상관없이 늘 합성 견본으로 돕니다."""
import io
import zipfile

import pytest

from ppgen import proto  # noqa: F401
import presentation_pb2

from ppgen.build import build_presentation, image_size, slide_lines
from ppgen.bundle import read_bundle
from ppgen.config import load_config
from ppgen.rtf import rtf_plain_lines
from ppgen.sample_template import (BACKGROUND_ARC, PRESENTATION_NAME, PRO_NAME, _png, build_sample_bundle,
                                   sample_bundle_bytes)
from ppgen.save import _url_to_arc, referenced_urls, save_output
from ppgen.template import load_template, look_name, media_actions, slide_of, text_elements, verse_boxes


@pytest.fixture(scope="module")
def sample_template(sample_bundle):
    return load_template(sample_bundle, load_config({}))


def _pres(bundle):
    p = presentation_pb2.Presentation()
    p.ParseFromString(bundle.pro_bytes)
    return p


def test_bundle_contents(sample_bundle):
    assert sample_bundle.pro_name == PRO_NAME == "샘플견본.pro"
    p = _pres(sample_bundle)
    assert p.name == PRESENTATION_NAME
    assert len(p.cue_groups) == 1
    assert [u.string for u in p.cue_groups[0].cue_identifiers] == [c.uuid.string for c in p.cues]
    assert list(sample_bundle.media) == [BACKGROUND_ARC]
    png = sample_bundle.media[BACKGROUND_ARC]
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    assert image_size(png) == (64, 36)
    assert len(png) < 2048


def test_media_url_matches_bundle_arcname(sample_bundle):
    p = _pres(sample_bundle)
    arcs = {_url_to_arc(u) for u in referenced_urls(p)} - {None}
    assert arcs == {BACKGROUND_ARC}


def test_load_template_finds_both_prototypes(sample_template):
    assert set(sample_template.protos) == {"lower_third", "verse"}
    lt = sample_template.protos["lower_third"]
    vs = sample_template.protos["verse"]
    assert look_name(lt) == "하단광고"
    assert look_name(vs) == "통자막"
    assert media_actions(vs) and not media_actions(lt)


def test_lower_third_prototype_format(sample_template):
    slide = slide_of(sample_template.prototype("lower_third"))
    assert (slide.size.width, slide.size.height) == (1920.0, 1080.0)
    tes = text_elements(slide)
    assert len(tes) == 1
    assert len(slide.elements) == 2  # 하단 바 도형 + 글상자
    el = tes[0].element
    rtf = el.text.rtf_data.decode("latin-1")
    assert len(rtf_plain_lines(el.text.rtf_data)) == 1
    assert "\\ansicpg949" in rtf and "AppleSDGothicNeo-Bold" in rtf
    assert "\\fs130" in rtf and "\\qc" in rtf and "\\f0" in rtf
    assert el.text.attributes.font.name == "AppleSDGothicNeo-Bold"
    assert el.text.attributes.font.size == 65.0
    ps = el.text.attributes.paragraph_style
    assert ps.alignment == ps.DESCRIPTOR.fields_by_name["alignment"].enum_type.values_by_name["ALIGNMENT_CENTER"].number


def test_verse_prototype_format(sample_template):
    slide = slide_of(sample_template.prototype("verse"))
    title, body = verse_boxes(slide)
    assert title.element.bounds.origin.y < body.element.bounds.origin.y
    assert title.element.text.attributes.font.size == 60.0
    assert body.element.text.attributes.font.size == 63.0
    for e, fs in ((title, "\\fs120"), (body, "\\fs126")):
        rtf = e.element.text.rtf_data.decode("latin-1")
        assert fs in rtf and "\\qc" not in rtf and "\\ansicpg949" in rtf
        ps = e.element.text.attributes.paragraph_style
        assert ps.alignment == ps.DESCRIPTOR.fields_by_name["alignment"].enum_type.values_by_name["ALIGNMENT_LEFT"].number
    el = media_actions(sample_template.protos["verse"])[0].media.element
    assert _url_to_arc(el.url.absolute_string) == BACKGROUND_ARC
    assert el.url.local.path == "Media/Assets/sample_background.png"
    assert (el.image.drawing.natural_size.width, el.image.drawing.natural_size.height) == (64.0, 36.0)


def test_prototypes_for_all_kinds(sample_template):
    counts = {k: len(text_elements(slide_of(sample_template.prototype(k))))
              for k in ("verse", "lower_third", "full_text", "image")}
    assert counts == {"verse": 2, "lower_third": 1, "full_text": 1, "image": 0}


def test_custom_look_names():
    b = build_sample_bundle(lower_third_look="자막바", fullscreen_look="전체자막")
    cfg = load_config({"propresenter": {"looks": {"lower_third": "자막바", "fullscreen": "전체자막"}}})
    t = load_template(b, cfg)
    assert look_name(t.protos["lower_third"]) == "자막바"


def test_fresh_uuids_each_build():
    a, b = _pres(build_sample_bundle()), _pres(build_sample_bundle())
    assert a.uuid.string != b.uuid.string
    assert a.cues[0].uuid.string != b.cues[0].uuid.string


def test_build_sample_subs_one_cue_per_non_image_page(subs, sample_template, theme, cfg):
    r = build_presentation(subs, sample_template, theme, cfg)
    n_pages = sum(len(i["pages"]) for i in subs["items"] if i["kind"] != "image")
    assert len(r.presentation.cues) == n_pages
    assert r.presentation.name == PRESENTATION_NAME
    assert {s["kind"] for s in r.slides} == {"verse", "lower_third", "full_text"}
    assert any("그림1" in w for w in r.warnings)  # 이미지 파일 없음


def test_build_all_four_kinds_with_image(subs, sample_template, theme, cfg, tmp_path):
    (tmp_path / "그림1.png").write_bytes(_png(8, 6, (200, 30, 30)))
    r = build_presentation(subs, sample_template, theme, cfg, images_dir=tmp_path)
    assert len(r.presentation.cues) == sum(len(i["pages"]) for i in subs["items"])
    assert [s["kind"] for s in r.slides].count("image") == 1
    assert {s["kind"] for s in r.slides} == {"verse", "lower_third", "full_text", "image"}
    assert not r.warnings
    assert list(r.new_media) == ["/Users/Shared/ProPresenter/Media/Assets/그림1.png"]
    img_cue = r.presentation.cues[[s["kind"] for s in r.slides].index("image")]
    assert slide_lines(img_cue) == []


def test_save_bundle_roundtrip(subs, sample_bundle, sample_template, theme, cfg, tmp_path):
    r = build_presentation(subs, sample_template, theme, cfg)
    paths = save_output(r, sample_bundle, tmp_path, "설교본문", "bundle")
    assert [p.name for p in paths] == ["설교본문.probundle"]
    with zipfile.ZipFile(paths[0]) as z:
        assert z.testzip() is None
        assert z.namelist()[-1] == "설교본문.pro"
    b = read_bundle(paths[0])
    assert b.pro_name == "설교본문.pro"
    assert b.media == {BACKGROUND_ARC: sample_bundle.media[BACKGROUND_ARC]}
    p = _pres(b)
    assert len(p.cues) == len(r.presentation.cues)
    assert [u.string for g in p.cue_groups for u in g.cue_identifiers] == [c.uuid.string for c in p.cues]


def test_sample_bundle_bytes_is_probundle(tmp_path):
    data = sample_bundle_bytes()
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert z.testzip() is None
        names = z.namelist()
    assert names == [BACKGROUND_ARC, PRO_NAME]
    f = tmp_path / "sample.probundle"
    f.write_bytes(data)
    b = read_bundle(f)
    t = load_template(b, load_config({}))
    assert set(t.protos) == {"lower_third", "verse"}
