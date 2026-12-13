"""성인예배 원고 규칙 시험: 빨간 글씨 = 자막, 빨간 글씨 속 밑줄 = 강조, 검은 밑줄 = 자막 아님.

extractor/sample_pdf.py가 지어낸 성인예배 견본 원고만 쓴다.
"""
import re

import pytest

import bible
import proauto
import sample_pdf as S
import structure


def norm(s):
    return re.sub(r"\s+", " ", s or "").strip()


def page_lines(page):
    if "verses" in page:
        return [line for v in page["verses"] for line in v["lines"]]
    return page.get("lines", [])


def em_text(item):
    return norm(" ".join(r["text"] for p in item["pages"] for ln in page_lines(p) for r in ln if r["em"]))


@pytest.fixture(scope="module")
def adult_cfg(extractor_dir):
    return proauto.load_config(str(extractor_dir / "config_adult.json"))


@pytest.fixture(scope="module", params=["rect", "line"])
def adult_doc(request, tmp_path_factory, extractor_dir):
    path = tmp_path_factory.mktemp(f"adult_{request.param}") / "adult.pdf"
    path.write_bytes(S.make_adult_sample_pdf(request.param))
    doc, _j, _h = proauto.run(str(path), str(path.parent / "out"),
                              config_path=str(extractor_dir / "config_adult.json"))
    return doc


def find(doc, text):
    hits = [it for it in doc["items"] if norm(text) in norm(it["text"])]
    assert len(hits) == 1, f"{text!r}: {len(hits)}개"
    return hits[0]


# ---------------------------------------------------------------- 전체 흐름

def test_meta(adult_doc):
    m = adult_doc["meta"]
    assert m["mode"] == "adult"
    assert (m["date"], m["service"], m["sermon_title"], m["passage"]) == (
        "260104", "주일예배", S.ADULT_SERMON_TITLE, S.ADULT_PASSAGE)


def test_item_order_and_kinds(adult_doc):
    got = [(it["kind"], it.get("title")) for it in adult_doc["items"]]
    assert got == [
        ("lower_third", None),                 # 첫째, …
        ("verse", "요한복음 1:3"),
        ("lower_third", None),                 # 짧은 빨간 글씨
        ("image", None),
        ("lower_third", None),                 # 둘째, …
        ("verse", "요한복음 1:4-5"),
        ("verse", "시편 23:1-2a"),
        ("verse", "로마서 12:2"),
        ("full_text", None),                   # 긴 빨간 글씨
        ("verse", "요한복음 1:12"),
    ]


def test_headings_start_sections(adult_doc):
    labels = [s["label"] for s in adult_doc["sections"]]
    assert S.ADULT_HEAD_1 in labels and S.ADULT_HEAD_2 in labels
    assert find(adult_doc, S.ADULT_HEAD_1)["kind"] == "lower_third"


def test_black_marks_are_not_subtitles(adult_doc):
    text = " ".join(it["text"] for it in adult_doc["items"])
    assert S.ADULT_BLACK_UL not in text           # 검은 밑줄
    assert "작은 시작" not in text
    assert "고요한 들판을 깨웠다" not in text       # 첫 쪽 본문(검은 글씨)
    assert "들어가는 말" not in text


def test_red_underline_is_emphasis(adult_doc):
    v3 = find(adult_doc, S.ADULT_V3_EM)
    assert em_text(v3) == S.ADULT_V3_EM + "."     # 밑줄 바로 뒤 마침표까지 강조
    assert em_text(find(adult_doc, S.ADULT_V5_EM)) == S.ADULT_V5_EM
    assert em_text(find(adult_doc, S.ADULT_LONG_EM)) == S.ADULT_LONG_EM
    assert em_text(find(adult_doc, S.ADULT_SHORT)) == ""


def test_verse_blocks(adult_doc):
    v45 = find(adult_doc, S.ADULT_V5_EM)
    verses = [v for p in v45["pages"] for v in p["verses"]]
    assert [v["num"] for v in verses] == [4, 5]
    assert verses[1]["blank_before"] is True
    cite = find(adult_doc, S.ADULT_CITE_V2_EM)
    nums = [v["num"] for p in cite["pages"] for v in p["verses"]]
    assert nums == [1, "2a"]
    assert "..." not in cite["text"]
    assert [v["num"] for p in find(adult_doc, S.ADULT_CITE2_EM)["pages"] for v in p["verses"]] == [2]


def test_auto_indent_on_verses(adult_doc):
    v = find(adult_doc, S.ADULT_V12)["pages"][0]["verses"][0]
    assert v["indent"] == " " * 8                # '12. ' 폭 (나눔바른고딕)
    v3 = find(adult_doc, S.ADULT_V3_EM)["pages"][0]["verses"][0]
    assert v3["indent"] == " " * 5


def test_out_of_passage_verse_needs_review(adult_doc):
    it = find(adult_doc, S.ADULT_V12)
    assert it["needs_review"] and it["review_reason"] == structure.REVIEW_OUT_OF_PASSAGE
    assert [r["item"] for r in adult_doc["review"]] == [it["id"]]


def test_cues(adult_doc):
    assert {"kind": "note", "text": S.ADULT_NOTE} in [{k: c[k] for k in ("kind", "text")}
                                                       for c in adult_doc["cues"] if c["kind"] == "note"]
    img = [it for it in adult_doc["items"] if it["kind"] == "image"][0]
    assert img["image"]["slot"] == S.IMAGE_SLOT and img["image"]["off"] is not None


def test_long_red_becomes_full_text_short_red_lower_third(adult_doc, adult_cfg):
    assert adult_cfg["theme"]["lower_third"]["max_pages"] == 1
    assert find(adult_doc, S.ADULT_LONG_EM)["kind"] == "full_text"
    lt = find(adult_doc, S.ADULT_SHORT)
    assert lt["kind"] == "lower_third" and len(lt["pages"]) == 1


def test_default_mode_ignores_red_verses_as_adult(extractor_dir, tmp_path):
    """같은 원고라도 기본 모드는 기존 규칙(밑줄 = 자막)을 그대로 쓴다."""
    path = tmp_path / "adult.pdf"
    path.write_bytes(S.make_adult_sample_pdf())
    doc, _j, _h = proauto.run(str(path), str(tmp_path / "out"))
    assert "mode" not in doc["meta"]
    assert any(S.ADULT_BLACK_UL in it["text"] for it in doc["items"])


# ---------------------------------------------------------------- 구절 해석

@pytest.mark.parametrize("lines, ref, nums", [
    (["3 가나다 라마바."], "요한복음 2:3", [3]),
    (["5 가나다.", "6 라마바 사아.", "이어지는 줄."], "요한복음 2:5-6", [5, 6]),
    (["[애3:22-23, 우리말성경]", "22 가나다.", "23 라마바. ..."], "예레미야애가 3:22-23a", [22, "23a"]),
    (["[삼상3:10, 우리말성경] 가나다 라마바."], "사무엘상 3:10", [10]),
    (["[롬 5:1-2]", "1 가나다?", "2 라마바?"], "로마서 5:1-2", [1, 2]),
    (["(시 23:1) 가나다."], "시편 23:1", [1]),
    (["[요한복음 3장 16절] 가나다."], "요한복음 3:16", [16]),
    (["1 가나다.", "14 라마바."], "요한복음 2:1, 14", [1, 14]),
])
def test_parse_numbered_verses(lines, ref, nums):
    p = bible.parse_numbered_verses(lines, "요한복음", 2)
    assert p["reference"] == ref
    assert [v["num"] for v in p["verses"]] == nums
    assert all(v["text"] and "..." not in v["text"] for v in p["verses"])


@pytest.mark.parametrize("lines", [["첫째, 가나다"], ["1. 목록 번호"], ["1) 목록 번호"], ["2026 년"]])
def test_parse_numbered_verses_rejects(lines):
    assert bible.parse_numbered_verses(lines, "요한복음", 2) is None


def test_numbered_verses_need_book():
    assert bible.parse_numbered_verses(["3 가나다."], None, None) is None
    assert bible.parse_numbered_verses(["[롬 8:1] 가나다."], None, None)["reference"] == "로마서 8:1"


def test_passage_verse_numbers():
    assert bible.passage_verse_numbers("요한복음 2:1-12") == set(range(1, 13))
    assert bible.passage_verse_numbers("요한복음 2") == set()


def test_auto_indent(adult_cfg):
    em = adult_cfg["char_em"]
    assert structure.auto_indent("2. ", em) == " " * 5
    assert structure.auto_indent("10. ", em) == " " * 8
    assert structure.auto_indent("", em) == ""
