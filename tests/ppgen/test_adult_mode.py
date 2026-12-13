"""성인예배 모드용 C단계 시험: 글상자가 더 붙은 하단자막 견본, theme.json으로 바꾸는 글상자 크기와 들여쓰기.
합성 견본만 씁니다."""
import copy
import json
from pathlib import Path

import pytest

from ppgen import proto  # noqa: F401
import presentation_pb2

from ppgen.build import (LT_STEP, LT_TWO_LINES, VERSE_LINE_H, VERSE_PAD_H, build_presentation)
from ppgen.bundle import Bundle
from ppgen.config import load_config
from ppgen.rtf import build_rtf, rtf_plain_lines
from ppgen.sample_template import build_sample_bundle
from ppgen.template import display_order, load_template, look_name, slide_of, text_elements, verse_boxes

ROOT = Path(__file__).resolve().parents[2]
STALE = "지난주 문구"


def _bundle_with_extra_lower_third_box() -> Bundle:
    """합성 견본의 하단자막 슬라이드마다 글상자를 하나 더 붙인 견본 (바 뒤에 남은 지난 문구 글상자 흉내)."""
    b = build_sample_bundle()
    pres = presentation_pb2.Presentation()
    pres.ParseFromString(b.pro_bytes)
    cfg = load_config({})
    n = 0
    for cue in display_order(pres):
        if look_name(cue) != cfg["looks"]["lower_third"]:
            continue
        slide = slide_of(cue)
        live = text_elements(slide)[0]
        extra = slide.elements.add()
        extra.CopyFrom(live)
        extra.element.uuid.string = f"EXTRA-{n}"
        extra.element.bounds.origin.y -= 6
        extra.element.text.rtf_data = build_rtf(live.element.text.rtf_data, [[(STALE, False)]], "#FFFFFF")
        n += 1
    assert n, "합성 견본에 하단자막 슬라이드가 있어야 함"
    return Bundle(pro_name=b.pro_name, pro_bytes=pres.SerializeToString(), media=dict(b.media))


def _subs(items):
    return {"schema": "proauto.subtitles/v1", "meta": {}, "sections": [{"id": "s1", "label": "", "kind": "section"}],
            "items": [dict(it, section="s1") for it in items]}


def _lt(id_, *lines):
    return {"id": id_, "kind": "lower_third", "text": " ".join(lines),
            "pages": [{"lines": [[{"text": ln, "em": False}] for ln in lines]}]}


def test_lower_third_template_with_extra_text_box():
    cfg = load_config({})
    tpl = load_template(_bundle_with_extra_lower_third_box(), cfg)
    assert len(text_elements(slide_of(tpl.protos["lower_third"]))) == 2
    r = build_presentation(_subs([_lt("i1", "새 하단자막 한 줄"), _lt("i2", "첫째 줄", "둘째 줄")]), tpl, {}, cfg)
    assert len(r.presentation.cues) == 2
    for cue, want in zip(r.presentation.cues, (["새 하단자막 한 줄"], ["첫째 줄", "둘째 줄"])):
        live, extra = text_elements(slide_of(cue))
        assert rtf_plain_lines(live.element.text.rtf_data) == want
        assert rtf_plain_lines(extra.element.text.rtf_data) == [STALE]   # 안 쓰는 글상자는 그대로


@pytest.fixture(scope="module")
def sample_tpl():
    return load_template(build_sample_bundle(), load_config({}))


def _verse_item(verses, title="견본서 3:9-10"):
    return {"id": "v1", "kind": "verse", "title": title, "text": "",
            "pages": [{"verses": verses}]}


def _verse(num, *lines, **extra):
    return dict({"num": num, "continued": False, "lines": [[{"text": t, "em": False}] for t in lines]}, **extra)


def test_default_geometry_unchanged(sample_tpl):
    """theme에 값이 없으면 예전 상수 그대로."""
    cfg = load_config({})
    subs = _subs([_lt("i1", "한 줄", "두 줄"), _lt("i2", "1", "2", "3"),
                  _verse_item([_verse(9, "가", "나")])])
    r = build_presentation(subs, sample_tpl, {}, cfg)
    lt2, lt3, vs = r.presentation.cues
    b2 = text_elements(slide_of(lt2))[0].element.bounds
    b3 = text_elements(slide_of(lt3))[0].element.bounds
    assert (b2.origin.y, b2.size.height) == pytest.approx(LT_TWO_LINES)
    assert (b3.origin.y, b3.size.height) == pytest.approx((LT_TWO_LINES[0] - LT_STEP, LT_TWO_LINES[1] + LT_STEP))
    _title, body = verse_boxes(slide_of(vs))
    assert body.element.bounds.size.height == pytest.approx(VERSE_PAD_H + VERSE_LINE_H * 2)
    assert rtf_plain_lines(body.element.text.rtf_data) == ["9. 가", "    나"]


def test_theme_geometry_and_verse_indent(sample_tpl):
    theme = {
        "verse": {"font_size": 60, "line_height_px": 85.5, "pad_px": 10.5, "continuation_indent": "auto",
                  "number_format": "{num}. "},
        "lower_third": {"two_line_box": [859, 191], "line_step": 91},
        "full_text": {"font_size": 55, "box_width": 1600, "alignment": "center"},
    }
    cfg = load_config(theme)
    subs = _subs([
        _lt("i1", "한 줄", "두 줄"), _lt("i2", "1", "2", "3"),
        _verse_item([_verse(9, "가", "나", indent="     "), _verse(10, "다", "라", indent="       ", blank_before=True),
                     _verse(11, "마", "바")]),
        {"id": "f1", "kind": "full_text", "text": "", "pages": [{"lines": [[{"text": "통자막", "em": False}]] * 3}]},
    ])
    r = build_presentation(subs, sample_tpl, theme, cfg)
    lt2, lt3, vs, ft = r.presentation.cues
    b2 = text_elements(slide_of(lt2))[0].element.bounds
    b3 = text_elements(slide_of(lt3))[0].element.bounds
    assert (b2.origin.y, b2.size.height) == pytest.approx((859, 191))
    assert (b3.origin.y, b3.size.height) == pytest.approx((859 - 91, 191 + 91))
    _title, body = verse_boxes(slide_of(vs))
    lines = rtf_plain_lines(body.element.text.rtf_data)
    # 절마다 B단계가 넣은 들여쓰기, 없으면("auto"인데 indent 없음) 기본 4칸
    assert lines == ["9. 가", "     나", "", "10. 다", "       라", "11. 마", "    바"]
    assert body.element.bounds.size.height == pytest.approx(10.5 + 85.5 * len(lines))
    fbox = text_elements(slide_of(ft))[0].element.bounds
    assert fbox.size.height == pytest.approx(10.5 + 85.5 * 55 / 60 * 3)


ADULT_THEME = ROOT / "extractor" / "theme_adult.json"


@pytest.mark.skipif(not ADULT_THEME.is_file(), reason="성인예배 theme_adult.json 없음")
def test_adult_theme_builds_with_sample_template(sample_tpl, subs):
    theme = json.loads(ADULT_THEME.read_text(encoding="utf-8"))
    cfg = load_config(theme)
    r = build_presentation(copy.deepcopy(subs), sample_tpl, theme, cfg)
    assert len(r.presentation.cues) == sum(len(i["pages"]) for i in subs["items"] if i["kind"] != "image")
