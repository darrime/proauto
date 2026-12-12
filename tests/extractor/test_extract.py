"""견본 원고(extractor/sample_pdf.py)로 A·B단계 전체(proauto.run)를 시험한다."""
import json
import re

import pymupdf
import pytest

import extract
import preview
import sample_pdf as S
import structure

TITLE_SECTION = "서론"


# ---------------------------------------------------------------- 도우미

def norm(s):
    return re.sub(r"\s+", " ", s or "").strip()


def items_of(doc, kind):
    return [it for it in doc["items"] if it["kind"] == kind]


def find_item(doc, text):
    """text를 담은 항목 하나를 찾는다(정확히 하나여야 함)."""
    hits = [it for it in doc["items"] if norm(text) in norm(it["text"])]
    assert len(hits) == 1, f"{text!r} 항목이 {len(hits)}개: {[h['id'] for h in hits]}"
    return hits[0]


def page_lines(page):
    if "verses" in page:
        return [line for v in page["verses"] for line in v["lines"]]
    return page.get("lines", [])


def runs_of(item):
    return [r for p in item["pages"] for line in page_lines(p) for r in line]


def em_text(item, sep=""):
    return sep.join(r["text"] for r in runs_of(item) if r["em"])


def line_texts(page):
    return ["".join(r["text"] for r in line) for line in page_lines(page)]


def section_label(doc, item):
    return next(s["label"] for s in doc["sections"] if s["id"] == item["section"])


def sentences(text):
    return [s for s in re.split(r"(?<=[.?!])\s+", text) if s]


# ---------------------------------------------------------------- 견본 PDF 자체

def test_sample_pdf_round_trips_hangul(sample_pdf_path):
    data = sample_pdf_path.read_bytes()
    assert data.startswith(b"%PDF")
    with pymupdf.open(sample_pdf_path) as d:
        assert d.page_count == 3
        text = "".join(p.get_text() for p in d)
    assert S.TITLE_LINE in text
    assert S.SECTION_1 in text and S.SECTION_2 in text
    assert norm(S.BLUE_TEXT) in norm(text)


def test_sample_pdf_imitates_exported_marks(sample_pdf_path):
    """밑줄은 얇은 가로선, 형광펜은 노란 사각형으로 그려져 있어야 한다(한글/Pages 내보내기와 같게)."""
    with pymupdf.open(sample_pdf_path) as d:
        drawings = [dr for p in d for dr in p.get_drawings()]
        spans = [s for p in d for b in p.get_text("dict")["blocks"] for line in b.get("lines", [])
                 for s in line["spans"]]
    underlines = [dr for dr in drawings if dr["rect"].height < 1.6 and dr["rect"].width >= 3]
    highlights = [dr for dr in drawings if dr["type"] == "f" and dr["rect"].height >= 1.6
                  and dr.get("fill") and dr["fill"][0] > 0.9 and dr["fill"][1] > 0.9 and dr["fill"][2] < 0.5]
    assert len(underlines) >= 15
    assert len(highlights) == 3                       # 제목 + 대지 제목 2개
    assert {extract.classify_color(s["color"], {}) for s in spans} == {"black", "red", "blue"}


def test_sample_pdf_main_writes_file(tmp_path):
    out = tmp_path / "sample.pdf"
    S.main([str(out), "--underline", "line"])
    assert out.read_bytes().startswith(b"%PDF")


# ---------------------------------------------------------------- 전체 결과

def test_meta(doc):
    meta = doc["meta"]
    assert meta["date"] == "261213"
    assert meta["service"] == "주일예배"
    assert meta["sermon_title"] == S.SERMON_TITLE
    assert meta["title_line"] == S.TITLE_LINE
    assert "요한복음" in meta["passage"]
    assert meta["passage"] == "요한복음 1:1-5"
    assert meta["source_file"] == "sample_sermon.pdf"
    assert meta["source_pages"] == 3


def test_output_files(extracted):
    assert extracted["json_path"].name == "sample_sermon.자막.json"
    on_disk = json.loads(extracted["json_path"].read_text(encoding="utf-8"))
    assert on_disk == extracted["doc"]
    assert S.SERMON_TITLE in extracted["html_path"].read_text(encoding="utf-8")


def test_item_kinds_and_order(doc):
    assert {it["kind"] for it in doc["items"]} == {"verse", "lower_third", "full_text", "image"}
    assert [it["kind"] for it in doc["items"]] == [
        "lower_third",   # 서론의 밑줄 한 문장
        "lower_third",   # #1 대지 제목
        "verse",         # (1절) -
        "lower_third",   # 강조가 있는 하단자막
        "image",         # [그림1 ON]
        "lower_third",   # 긴 하단자막 (2장)
        "full_text",     # 파란 글씨
        "lower_third",   # #2 대지 제목
        "verse",         # (요한복음 1장 1절, 4절)
        "lower_third",   # 빨간 글씨만 (확인 필요)
        "full_text",     # 너무 긴 하단자막 → 통자막
    ]
    assert len({it["id"] for it in doc["items"]}) == len(doc["items"])


def test_summary(doc):
    s = doc["summary"]
    assert {k: v["items"] for k, v in s.items()} == {"lower_third": 6, "verse": 2, "image": 1, "full_text": 2}
    for kind, v in s.items():
        assert v["pages"] == sum(max(1, len(it["pages"])) for it in items_of(doc, kind))


def test_sections(doc):
    assert [s["label"] for s in doc["sections"]] == [TITLE_SECTION, S.SECTION_1, S.SECTION_2]
    assert all(s["kind"] == "section" for s in doc["sections"])
    for label in (S.SECTION_1, S.SECTION_2):         # 대지 제목은 하단자막으로도 뜬다
        it = next(i for i in doc["items"] if i["text"] == label)
        assert it["kind"] == "lower_third" and section_label(doc, it) == label
    assert all(S.TITLE_LINE not in it["text"] and S.SERMON_TITLE not in it["text"] for it in doc["items"])


# ---------------------------------------------------------------- 성경구절

def test_verse_without_book_uses_title_passage(doc):
    it = find_item(doc, S.VERSE_1_TEXT)
    assert it["kind"] == "verse"
    assert it["title"] == "요한복음 1:1"
    assert it["reference"] == {"book": "요한복음", "chapter": 1, "verses": "1"}
    assert section_label(doc, it) == S.SECTION_1
    assert len(it["pages"]) == 1
    (v,) = it["pages"][0]["verses"]
    assert v["num"] == 1 and v["continued"] is False and v["blank_before"] is False
    assert norm(v["text"]) == S.VERSE_1_TEXT
    assert "(1절)" not in it["text"]


def test_verse_with_book_and_non_consecutive_verses(doc):
    it = find_item(doc, S.VERSE_PAIR_1)
    assert it["kind"] == "verse"
    assert it["title"] == "요한복음 1:1, 4"
    assert it["reference"] == {"book": "요한복음", "chapter": 1, "verses": "1,4"}
    assert section_label(doc, it) == S.SECTION_2
    verses = [v for p in it["pages"] for v in p["verses"]]
    assert [v["num"] for v in verses] == [1, 4]
    assert [norm(v["text"]) for v in verses] == [S.VERSE_PAIR_1, S.VERSE_PAIR_4]
    assert [v["blank_before"] for v in verses] == [False, True]   # 이어지지 않는 절 사이 빈 줄
    assert em_text(it) == S.VERSE_PAIR_4_EM                         # 밑줄 안의 빨간 글씨


# ---------------------------------------------------------------- 하단자막 / 통자막

def test_short_lower_third(doc, proauto_cfg):
    it = find_item(doc, S.LT_SHORT)
    assert it["kind"] == "lower_third"
    assert it["text"] == S.LT_SHORT                   # 같은 문단의 표시 없는 앞뒤 글은 빠진다
    assert section_label(doc, it) == TITLE_SECTION
    assert len(it["pages"]) == 1
    assert len(it["pages"][0]["lines"]) <= proauto_cfg["theme"]["lower_third"]["max_lines"]
    assert not em_text(it)
    assert not it.get("needs_review")


def test_lower_third_emphasis(doc):
    it = find_item(doc, S.LT_EMPH)
    assert it["kind"] == "lower_third"
    assert it["text"] == S.LT_EMPH
    em_runs = [r for r in runs_of(it) if r["em"]]
    assert em_runs and all(r["em"] is True for r in em_runs)
    assert em_text(it, " ") == S.LT_EMPH_EM
    plain = norm(" ".join(r["text"] for r in runs_of(it) if not r["em"]))
    assert S.LT_EMPH_BEFORE.strip() in plain and S.LT_EMPH_AFTER.strip() in plain


def test_long_lower_third_splits_into_two_pages(doc, proauto_cfg):
    it = find_item(doc, S.LT_LONG)
    assert it["kind"] == "lower_third"
    assert len(it["pages"]) == 2
    max_lines = proauto_cfg["theme"]["lower_third"]["max_lines"]
    assert all(1 <= len(p["lines"]) <= max_lines for p in it["pages"])
    assert norm(" ".join(t for p in it["pages"] for t in line_texts(p))) == S.LT_LONG


def test_too_long_lower_third_becomes_full_text(doc):
    it = find_item(doc, S.LT_TOO_LONG)
    assert it["kind"] == "full_text"
    assert it["converted_from"] == "lower_third"
    assert it["note"] == structure.NOTE_CONVERTED
    assert it["text"] == S.LT_TOO_LONG               # 2쪽 끝에서 3쪽으로 넘어간 밑줄 문단이 하나로 이어짐
    assert it["source"]["page"] == 2


def test_blue_text_is_full_text(doc, proauto_cfg):
    it = find_item(doc, S.BLUE_TEXT)
    assert it["kind"] == "full_text"
    assert it["text"] == S.BLUE_TEXT
    assert "converted_from" not in it and not it.get("needs_review")
    assert not em_text(it)
    max_rows = proauto_cfg["theme"]["full_text"]["max_rows"]
    assert all(len(p["lines"]) <= max_rows for p in it["pages"])


def test_lines_reproduce_item_text(doc):
    for it in doc["items"]:
        if it["kind"] in ("lower_third", "full_text"):
            joined = " ".join(t for p in it["pages"] for t in line_texts(p))
            assert norm(joined) == norm(it["text"]), it["id"]
        elif it["kind"] == "verse":
            for p in it["pages"]:
                for v in p["verses"]:
                    assert norm(" ".join("".join(r["text"] for r in line) for line in v["lines"])) == norm(v["text"])


# ---------------------------------------------------------------- 이미지 / 진행 표시 / 확인 필요

def test_image_slot(doc):
    (it,) = items_of(doc, "image")
    assert it["text"] == f"[{S.IMAGE_SLOT}]"
    assert it["pages"] == [{"slot": S.IMAGE_SLOT}]
    img = it["image"]
    assert img["slot"] == S.IMAGE_SLOT and img["file"] is None
    assert img["on"]["page"] == 1 and img["off"]["page"] == 1
    assert img["off"]["line"] > img["on"]["line"]
    assert section_label(doc, it) == S.SECTION_1
    assert not any(c["kind"] == "image_off" for c in doc["cues"])
    assert not any("[그림" in i["text"] or "ON]" in i["text"] for i in doc["items"] if i["kind"] != "image")


def test_cue_note(doc):
    assert [(c["kind"], c["text"]) for c in doc["cues"]] == [("note", S.CUE_NOTE)]
    assert doc["cues"][0]["source"]["page"] == 1
    assert not any(S.CUE_NOTE in it["text"] for it in doc["items"])


def test_red_only_is_flagged_for_review(doc):
    it = find_item(doc, S.RED_ONLY)
    assert it["kind"] == "lower_third"
    assert it["needs_review"] is True
    assert it["review_reason"] == structure.REVIEW_RED_ONLY
    assert not em_text(it)                            # 밑줄이 없으니 강조가 아니다
    assert doc["review"] == [{"item": it["id"], "reason": structure.REVIEW_RED_ONLY, "text": S.RED_ONLY}]


def test_unmarked_body_text_is_not_a_subtitle(doc):
    texts = [norm(it["text"]) for it in doc["items"]]
    texts += [norm(" ".join(line_texts(p))) for it in doc["items"] for p in it["pages"]]
    texts += [norm(r["text"]) for r in doc["review"]] + [norm(c.get("text")) for c in doc["cues"]]
    for para in S.BODY:
        for sent in sentences(para):
            assert not any(sent in t for t in texts), sent


# ---------------------------------------------------------------- 스키마 / 미리보기

def test_output_matches_schema(doc, extracted, extractor_dir):
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads((extractor_dir / "schema.json").read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)
    errors = [f"{list(e.path)}: {e.message}" for e in validator.iter_errors(doc)]
    assert not errors
    validator.validate(json.loads(extracted["json_path"].read_text(encoding="utf-8")))


def test_preview_render(doc, proauto_cfg):
    html = preview.render(doc, proauto_cfg["theme"])
    assert html.startswith("<!DOCTYPE html>")
    assert S.SERMON_TITLE in html
    assert "확인이 필요한 자막 1개" in html
    assert S.CUE_NOTE in html
    for it in doc["items"]:
        assert f'id="{it["id"]}-1"' in html
    assert html.count('class="card') == sum(max(1, len(it["pages"])) for it in doc["items"])
