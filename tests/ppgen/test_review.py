import base64
import html as _html
import json
from pathlib import Path

from ppgen.review import build_review_html, slide_rows

FIX = Path(__file__).resolve().parents[1] / "fixtures"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x01" * 16
JPEG = b"\xff\xd8\xff\xe0" + b"\x02" * 16


def _subs():
    return json.loads((FIX / "sample_subs.json").read_text(encoding="utf-8"))


def test_slide_rows_one_per_page_in_order():
    subs = _subs()
    rows = slide_rows(subs)
    total_pages = sum(len(i["pages"]) for i in subs["items"])
    assert len(rows) == total_pages
    first = subs["items"][0]
    assert rows[0]["kind"] == first["kind"] and rows[0]["item_id"] == first["id"]
    img_ids = [i["id"] for i in subs["items"] if i["kind"] == "image"]
    assert img_ids and any(r["kind"] == "image" and r["item_id"] == img_ids[0] for r in rows)
    assert rows[0]["source_page"] == first["source"]["page"]


def test_rows_from_build_follow_built_slides():
    from ppgen.review import rows_from_build
    subs = _subs()
    built = [{"item_id": i["id"], "kind": i["kind"], "page": 1, "text": "x"}
             for i in subs["items"] if i["kind"] != "image"]
    rows = rows_from_build(subs, built)
    assert [r["item_id"] for r in rows] == [b["item_id"] for b in built]
    assert all(r["kind"] != "image" for r in rows)


def test_review_html_has_thumbnails_texts_and_meta(tmp_path):
    subs = _subs()
    n = len(slide_rows(subs))
    texts = [f"슬라이드 {i + 1} <글자> & 확인" for i in range(n)]
    thumbs = [PNG if i % 2 == 0 else JPEG for i in range(n)]
    thumbs[3] = None
    out = build_review_html(subs, texts, thumbs, tmp_path / "검수.html")
    html = out.read_text(encoding="utf-8")
    assert out == tmp_path / "검수.html"
    assert "data:image/png;base64," + base64.b64encode(PNG).decode() in html
    assert "data:image/jpeg;base64," + base64.b64encode(JPEG).decode() in html
    assert "슬라이드 1 &lt;글자&gt; &amp; 확인" in html  # escaped
    assert "썸네일 없음" in html
    meta = subs["meta"]
    assert _html.escape(meta["sermon_title"]) in html and _html.escape(meta["passage"]) in html
    assert _html.escape(meta["source_file"]) in html
    assert "성경구절" in html and "하단자막" in html and "통자막" in html and "이미지" in html
    assert 'class="row missing"' in html
    assert "썸네일 1장 없음" in html


def test_review_html_without_any_thumbnails(tmp_path):
    subs = _subs()
    n = len(slide_rows(subs))
    out = build_review_html(subs, ["t"] * n, [], tmp_path / "r.html")
    html = out.read_text(encoding="utf-8")
    assert html.count("썸네일 없음") >= n


def test_review_html_flags_count_mismatch(tmp_path):
    subs = _subs()
    out = build_review_html(subs, ["a", "b"], [None, None], tmp_path / "r.html")
    html = out.read_text(encoding="utf-8")
    assert "슬라이드 수가 다릅니다" in html
