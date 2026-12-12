"""교회 실제 견본·정답 슬라이드와 비교하는 시험 (공개 저장소에는 견본과 정답이 없어 보통 건너뜀).

돌리려면 세 파일을 환경 변수로 알려 줍니다.

    PROAUTO_TEMPLATE=<교회에서 내보낸 견본 .probundle>
    PROAUTO_ANSWER_KEY=<같은 설교의 교회 슬라이드를 풀어 둔 정답 JSON>
    PROAUTO_SUBS=<같은 설교 원고로 만든 자막 JSON>   (없으면 정답 JSON 옆의 sample_subs.json)

정답 JSON 형식: {"presentation": 이름, "slides": [{"kind", "look", "boxes": [{"bounds": [x, y, w, h],
"font_pt", "align", "lines": [{"text", "em": [강조 글자, ...]}]}]}, ...]} (ProPresenter 화면 순서).

A/B단계(원고 추출·줄나눔)가 교회와 다르게 나눈 슬라이드는 C단계 문제가 아니므로, 글자 비교는
입력(B 결과)의 줄나눔·글자가 교회와 같은 슬라이드에 대해서만 합니다.
"""
import json
import os
import re
from pathlib import Path

import pytest

from ppgen.build import build_presentation, slide_lines
from ppgen.bundle import read_bundle
from ppgen.config import emphasis_hex
from ppgen.rtf import rtf_runs
from ppgen.template import load_template, slide_of, text_elements, verse_boxes


def _env_file(name: str) -> Path | None:
    value = os.environ.get(name)
    if not value:
        return None
    p = Path(value).expanduser()
    return p if p.is_file() else None


TEMPLATE = _env_file("PROAUTO_TEMPLATE")
ANSWER_KEY = _env_file("PROAUTO_ANSWER_KEY")

pytestmark = pytest.mark.skipif(
    not (TEMPLATE and ANSWER_KEY),
    reason="교회 견본/정답이 없음 (PROAUTO_TEMPLATE, PROAUTO_ANSWER_KEY 환경 변수로 지정)")


@pytest.fixture(scope="module")
def answer_key():
    return json.loads(ANSWER_KEY.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def church_subs():
    p = _env_file("PROAUTO_SUBS") or (ANSWER_KEY.parent / "sample_subs.json")
    if not p.is_file():
        pytest.skip("교회 정답과 같은 설교의 자막 JSON이 없음 (PROAUTO_SUBS)")
    return json.loads(p.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def church_bundle():
    return read_bundle(TEMPLATE)


@pytest.fixture(scope="module")
def church_template(church_bundle, cfg):
    return load_template(church_bundle, cfg)


@pytest.fixture(scope="module")
def church_built(church_subs, church_template, theme, cfg):
    return build_presentation(church_subs, church_template, theme, cfg)


def _pairs(church_built, answer_key, kind):
    """(만든 cue, 슬라이드 정보, 정답 슬라이드) 중 kind인 것."""
    return [(c, i, k) for c, i, k in zip(church_built.presentation.cues, church_built.slides, answer_key["slides"])
            if i["kind"] == kind]


def _key_lines(box) -> list[str]:
    return [ln["text"] for ln in box["lines"]]


def _squash(lines) -> str:
    return "".join(lines).replace(" ", "")


def _strip_numbers(lines) -> list[str]:
    return [re.sub(r"^\d+\.\s*", "", ln.strip()) for ln in lines if ln.strip()]


def _subs_page(church_subs, info) -> dict:
    item = next(i for i in church_subs["items"] if i["id"] == info["item_id"])
    return item["pages"][info["page"] - 1]


def _body_em(cue, emph: str) -> str:
    body = verse_boxes(slide_of(cue))[1]
    lines, _ = rtf_runs(body.element.text.rtf_data)
    return "".join(t for ln in lines for t, c in ln if c == emph).replace(" ", "")


def test_church_template_matches_key(church_bundle, church_template, answer_key):
    from ppgen import proto  # noqa: F401
    import presentation_pb2
    p = presentation_pb2.Presentation()
    p.ParseFromString(church_bundle.pro_bytes)
    assert len(p.cues) == len(answer_key["slides"])
    assert p.name == answer_key["presentation"]
    assert set(church_template.protos) == {"lower_third", "verse"}


def test_slide_kinds_match_church(church_built, answer_key):
    assert [s["kind"] for s in church_built.slides] == [s["kind"] for s in answer_key["slides"]]


def test_verse_titles_match_church(church_built, answer_key):
    pairs = _pairs(church_built, answer_key, "verse")
    assert pairs
    for cue, _info, key in pairs:
        assert slide_lines(cue)[0] == _key_lines(key["boxes"][0])


def test_verse_text_matches_church(church_built, church_subs, answer_key):
    """B의 줄나눔·글자가 교회와 같은 성경구절은 C 결과가 교회 슬라이드와 글자 그대로 같아야 함
    (번호 표기, 이어지는 줄 들여쓰기, 빈 줄)."""
    checked = 0
    for cue, info, key in _pairs(church_built, answer_key, "verse"):
        want = _key_lines(key["boxes"][1])
        page = _subs_page(church_subs, info)
        b_lines = ["".join(r["text"] for r in ln) for v in page["verses"] for ln in v["lines"]]
        if _strip_numbers(b_lines) != _strip_numbers(want):
            continue  # A/B가 교회와 다르게 나눔: C 문제 아님
        body = slide_lines(cue)[1]
        assert [ln.rstrip() for ln in body] == [ln.rstrip() for ln in want]
        checked += 1
    assert checked >= 1


def test_emphasis_text_matches_church(church_built, answer_key, theme, cfg):
    """글자가 교회와 같은 성경구절은 강조 글자(공백 무시)도 교회와 같아야 함."""
    emph = emphasis_hex(theme, cfg).upper()
    checked = 0
    for cue, _info, key in _pairs(church_built, answer_key, "verse"):
        want_lines = _key_lines(key["boxes"][1])
        if _squash(slide_lines(cue)[1]) != _squash(want_lines):
            continue
        want = "".join(e for ln in key["boxes"][1]["lines"] for e in ln["em"]).replace(" ", "")
        assert _body_em(cue, emph) == want
        checked += 1
    assert checked >= 1


def test_lower_third_matches_church(church_built, answer_key):
    """글자가 교회와 같은 하단자막은 줄나눔과 글상자 위치·크기도 교회와 같아야 함."""
    checked = 0
    for cue, _info, key in _pairs(church_built, answer_key, "lower_third"):
        want = _key_lines(key["boxes"][0])
        got = slide_lines(cue)[0]
        if _squash(got) != _squash(want):
            continue
        assert [ln.rstrip() for ln in got] == [ln.rstrip() for ln in want]
        b = text_elements(slide_of(cue))[0].element.bounds
        got_bounds = [b.origin.x, b.origin.y, b.size.width, b.size.height]
        # 교회 슬라이드도 손으로 옮긴 탓에 같은 줄 수끼리 몇 px씩 다름 (예: y 873~876, 838~841)
        assert all(abs(g - k) <= 5 for g, k in zip(got_bounds, key["boxes"][0]["bounds"]))
        checked += 1
    assert checked >= 1
