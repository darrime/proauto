"""D2: 검수 화면. ProPresenter가 실제로 그린 썸네일과 원고 글자를 슬라이드별로 나란히 보여주는 HTML 한 장."""
from __future__ import annotations

import base64
import html
from pathlib import Path

KIND_LABEL = {"verse": "성경구절", "lower_third": "하단자막", "full_text": "통자막", "image": "이미지"}


def slide_rows(subs: dict) -> list[dict]:
    """중간 결과(proauto.subtitles/v1)를 슬라이드 순서로 펼칩니다: 페이지 하나 = 슬라이드 하나."""
    rows: list[dict] = []
    for item in subs.get("items", []):
        src = item.get("source") or {}
        pages = item.get("pages") or [{}]
        for p_i, _page in enumerate(pages):
            rows.append({
                "index": len(rows) + 1,
                "kind": item.get("kind"),
                "item_id": item.get("id"),
                "section": item.get("section"),
                "page_in_item": p_i + 1,
                "pages_in_item": len(pages),
                "title": item.get("title") or ((item.get("image") or {}).get("slot")),
                "source_page": src.get("page"),
                "source_line": src.get("line"),
            })
    return rows


def rows_from_build(subs: dict, built_slides: list[dict]) -> list[dict]:
    """생성기가 실제로 만든 슬라이드 목록(BuildResult.slides)을 검수 화면 행으로 바꿉니다.
    이미지 파일이 없어 건너뛴 항목처럼, 원고 페이지와 슬라이드 수가 다를 때 이 목록을 씁니다."""
    by_id = {it.get("id"): it for it in subs.get("items", [])}
    rows: list[dict] = []
    for s in built_slides:
        item = by_id.get(s.get("item_id")) or {}
        src = item.get("source") or {}
        rows.append({
            "index": len(rows) + 1,
            "kind": s.get("kind") or item.get("kind"),
            "item_id": s.get("item_id"),
            "section": item.get("section"),
            "page_in_item": s.get("page", 1),
            "pages_in_item": len(item.get("pages") or [1]),
            "title": item.get("title") or ((item.get("image") or {}).get("slot")),
            "source_page": src.get("page"),
            "source_line": src.get("line"),
        })
    return rows


def _data_uri(img: bytes) -> str:
    mime = "image/png" if img[:8] == b"\x89PNG\r\n\x1a\n" else "image/jpeg"
    return f"data:{mime};base64,{base64.b64encode(img).decode('ascii')}"


_CSS = """
body{font-family:-apple-system,"Apple SD Gothic Neo","Malgun Gothic",sans-serif;margin:24px;color:#1d1d1f;background:#fafafa}
h1{font-size:22px;margin:0 0 4px}
.meta{color:#555;margin:0 0 12px;line-height:1.6}
.summary{display:flex;gap:16px;flex-wrap:wrap;margin:8px 0 16px}
.summary span{background:#fff;border:1px solid #ddd;border-radius:8px;padding:4px 10px}
.warn{background:#fff4e5;border:1px solid #f0a020;border-radius:8px;padding:8px 12px;margin:8px 0 16px}
table{border-collapse:collapse;width:100%;background:#fff}
th,td{border-bottom:1px solid #e5e5e5;padding:10px;vertical-align:top;text-align:left}
th{background:#f2f2f2;font-weight:600;position:sticky;top:0}
td.no{width:40px;color:#888}
td.kind{width:90px}
td.thumb{width:400px}
td.thumb img{width:384px;border:1px solid #ccc;border-radius:4px;background:#000}
td.text{white-space:pre-wrap;font-size:15px;line-height:1.5}
.src{color:#888;font-size:12px;margin-top:6px}
.none{display:inline-block;width:384px;height:216px;line-height:216px;text-align:center;border:1px dashed #d33;color:#d33;border-radius:4px}
tr.missing{background:#fff7f7}
.k-verse{color:#0a6}.k-lower_third{color:#06c}.k-full_text{color:#a50}.k-image{color:#a0a}
"""


def build_review_html(subs: dict, slide_texts: list[str], thumbs: list[bytes | None], out: str | Path,
                      *, pp_info: dict | None = None, rows: list[dict] | None = None) -> Path:
    """검수용 HTML 한 장을 out에 씁니다 (썸네일은 파일 안에 넣어서 혼자 열림).

    slide_texts: 슬라이드마다 넣은 글자 (생성기가 넣은 글자 또는 ProPresenter API가 돌려준 글자)
    thumbs: 슬라이드마다 ProPresenter 썸네일 바이트, 못 받은 장은 None (빈 목록이면 전부 없음)
    pp_info: 선택. {"version": ..., "presentation": 이름, "library": ...} 같은 표시용 정보
    rows: 선택. rows_from_build()로 만든 행 목록 (없으면 원고 페이지 순서로 만듦)
    """
    out = Path(out)
    meta = subs.get("meta") or {}
    rows = rows if rows is not None else slide_rows(subs)
    n = max(len(rows), len(slide_texts), len(thumbs))
    thumbs_full = list(thumbs) + [None] * (n - len(thumbs))
    missing = sum(1 for t in thumbs_full if not t)

    counts: dict[str, int] = {}
    for r in rows:
        counts[r["kind"]] = counts.get(r["kind"], 0) + 1

    e = html.escape
    parts = [
        "<!DOCTYPE html><html lang='ko'><head><meta charset='utf-8'>",
        f"<title>자막 검수 {e(str(meta.get('date', '')))}</title><style>{_CSS}</style></head><body>",
        f"<h1>자막 검수: {e(str(meta.get('date', '')))} {e(str(meta.get('service', '')))}</h1>",
        "<p class='meta'>",
        f"설교 제목: {e(str(meta.get('sermon_title', '')))}<br>",
        f"본문: {e(str(meta.get('passage', '')))}<br>",
        f"원고: {e(str(meta.get('source_file', '')))}",
    ]
    if pp_info:
        info = " · ".join(f"{e(str(k))}: {e(str(v))}" for k, v in pp_info.items() if v not in (None, ""))
        parts.append(f"<br>ProPresenter: {info}")
    parts.append("</p><div class='summary'>")
    parts.append(f"<span>전체 {len(rows)}장</span>")
    for kind, label in KIND_LABEL.items():
        if counts.get(kind):
            parts.append(f"<span class='k-{kind}'>{label} {counts[kind]}장</span>")
    parts.append(f"<span>썸네일 {n - missing}장 받음</span>")
    if missing:
        parts.append(f"<span style='color:#d33'>썸네일 {missing}장 없음</span>")
    parts.append("</div>")

    if len(slide_texts) != len(rows) or (thumbs and len(thumbs) != len(rows)):
        parts.append(
            "<div class='warn'>슬라이드 수가 다릅니다: 원고 기준 "
            f"{len(rows)}장, 글자 {len(slide_texts)}장, 썸네일 {len(thumbs)}장. "
            "ProPresenter에 들어간 프레젠테이션이 이번에 만든 것이 맞는지 확인하세요.</div>"
        )

    parts.append("<table><thead><tr><th>번호</th><th>유형</th><th>ProPresenter 화면</th><th>넣은 글자</th></tr></thead><tbody>")
    for i in range(n):
        r = rows[i] if i < len(rows) else {}
        kind = r.get("kind") or ""
        label = KIND_LABEL.get(kind, kind or "?")
        thumb = thumbs_full[i]
        text = slide_texts[i] if i < len(slide_texts) else ""
        cls = "row missing" if not thumb else "row"
        parts.append(f'<tr class="{cls}"><td class="no">{i + 1}</td>')
        extra = ""
        if r.get("pages_in_item", 1) > 1:
            extra = f"<div class='src'>{r['page_in_item']}/{r['pages_in_item']}쪽</div>"
        parts.append(f"<td class='kind k-{e(kind)}'>{e(label)}{extra}</td>")
        if thumb:
            parts.append(f"<td class='thumb'><img alt='슬라이드 {i + 1}' src='{_data_uri(thumb)}'></td>")
        else:
            parts.append("<td class='thumb'><span class='none'>썸네일 없음</span></td>")
        src = []
        if r.get("title"):
            src.append(str(r["title"]))
        if r.get("source_page"):
            loc = f"원고 {r['source_page']}쪽"
            if r.get("source_line"):
                loc += f" {r['source_line']}줄 근처"
            src.append(loc)
        src_html = f"<div class='src'>{e(' · '.join(src))}</div>" if src else ""
        parts.append(f"<td class='text'>{e(text)}{src_html}</td></tr>")
    parts.append("</tbody></table></body></html>")

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(parts), encoding="utf-8")
    return out
