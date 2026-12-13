"""중간 결과(JSON)를 사람이 확인할 수 있는 HTML 미리보기로 만든다. 인터넷 없이 브라우저로 열린다."""
from __future__ import annotations

import html

TYPE_LABEL = {"verse": "성경구절 통자막", "lower_third": "하단자막", "full_text": "통자막(추가)", "image": "이미지"}


def esc(s):
    return html.escape(str(s) if s is not None else "")


def render_runs(runs):
    out = []
    for r in runs:
        t = esc(r["text"])
        out.append(f'<span class="em">{t}</span>' if r["em"] else t)
    return "".join(out)


def page_html(item, page, idx, theme):
    vc, lc, fc = theme["verse"], theme["lower_third"], theme["full_text"]
    kind = item["kind"]
    if kind == "verse":
        body = []
        default_indent = vc.get("continuation_indent", "    ")
        if default_indent == "auto":
            default_indent = "    "
        for v in page["verses"]:
            indent = v.get("indent", default_indent)
            if v.get("blank_before"):
                body.append('<div class="vl">&nbsp;</div>')
            prefix = vc["number_format"].format(num=v["num"]) if (v["num"] is not None and not v["continued"]) else indent
            for i, l in enumerate(v["lines"]):
                lead = prefix if i == 0 else indent
                body.append(f'<div class="vl">{esc(lead)}{render_runs(l)}</div>')
        inner = (f'<div class="vtitle" style="font-size:{vc["title_font_size"]}px">{esc(item["title"])}</div>'
                 f'<div class="vbox" style="font-size:{vc["font_size"]}px;width:{vc["box_width"]}px">{"".join(body)}</div>')
        if (theme.get("preview") or {}).get("rule_y") is not None:
            inner = '<div class="rule"></div>' + inner
        cls = "bg-paper"
    elif kind == "lower_third":
        lines = "".join(f"<div>{render_runs(l)}</div>" for l in page["lines"])
        inner = (f'<div class="bar"><div class="lt" style="font-size:{lc["font_size"]}px;width:{lc["box_width"]}px">'
                 f'{lines}</div></div>')
        cls = "bg-stage"
    elif kind == "full_text":
        lines = "".join(f"<div>{render_runs(l) or '&nbsp;'}</div>" for l in page["lines"])
        al = fc.get("alignment", "center")
        inner = f'<div class="fs" style="font-size:{fc["font_size"]}px;width:{fc["box_width"]}px;text-align:{al}">{lines}</div>'
        cls = "bg-paper"
    else:
        inner = f'<div class="img">{esc(item["image"]["slot"])}<small>이미지 자리</small></div>'
        cls = "bg-paper"
    n = max(1, len(item["pages"]))
    pg = f" · {idx}/{n}장" if n > 1 else ""
    src = item.get("source") or {}
    where = f' · 원고 {esc(src["page"])}쪽 {esc(src.get("line"))}번째 줄' if src.get("page") else ""
    extra = ""
    if idx == 1:
        if item.get("needs_review"):
            extra += f'<div class="flag">확인 필요: {esc(item["review_reason"])}</div>'
        if item.get("note"):
            extra += f'<div class="note">{esc(item["note"])}</div>'
        if kind == "image" and item["image"].get("off"):
            off = item["image"]["off"]
            extra += f'<div class="note">OFF: 원고 {esc(off["page"])}쪽 {esc(off.get("line"))}번째 줄</div>'
    return (f'<figure class="card t-{esc(kind)}" id="{esc(item["id"])}-{idx}">'
            f'<div class="frame"><div class="slide {cls}">{inner}</div></div>'
            f'<figcaption><b>{esc(item["id"])}</b> {esc(TYPE_LABEL.get(kind, kind))}{pg}{where}{extra}</figcaption></figure>')


CSS = """
:root{--em:%(em)s;--txt:%(txt)s}
*{box-sizing:border-box}
body{margin:0;font-family:"Apple SD Gothic Neo","Malgun Gothic","Noto Sans KR",sans-serif;background:#f4f4f2;color:#222}
header{padding:20px 28px;background:#fff;border-bottom:1px solid #ddd;position:sticky;top:0;z-index:5}
header h1{font-size:20px;margin:0 0 6px}
header .meta{font-size:13px;color:#666}
.chips{margin-top:10px;display:flex;gap:8px;flex-wrap:wrap}
.chip{font-size:12px;padding:3px 10px;border-radius:99px;background:#eee;cursor:pointer;user-select:none}
.chip.off{opacity:.35}
main{padding:20px 28px}
section h2{font-size:16px;margin:26px 0 10px;padding-left:8px;border-left:4px solid #8C1D40}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(420px,100%%),1fr));gap:18px}
.card{margin:0;background:#fff;border-radius:8px;padding:10px;box-shadow:0 1px 3px rgba(0,0,0,.08)}
.frame{width:100%%;aspect-ratio:16/9;overflow:hidden;position:relative;border-radius:4px}
.slide{width:1920px;height:1080px;transform-origin:0 0;position:absolute;left:0;top:0;color:var(--txt);font-weight:700}
.bg-paper{background:#e7e4df}
.bg-stage{background:linear-gradient(90deg,#c9a77a 0 2%%,#b58f5f 2%% 4%%) 0 0/120px 100%%}
.vtitle{position:absolute;left:190px;top:150px}
.vbox{position:absolute;left:190px;top:250px;border-top:2px solid #999;padding-top:16px;line-height:1.45}
.vl{white-space:pre}
.lt div,.fs div{white-space:nowrap}
.blank{height:1.45em}
.bar{position:absolute;left:0;right:0;bottom:60px;height:250px;background:rgba(235,233,230,.93);display:flex;align-items:center;justify-content:center;border-top:12px solid rgba(120,120,120,.6)}
.lt{text-align:center;line-height:1.5}
.fs{position:absolute;left:160px;top:50%%;transform:translateY(-55%%);line-height:1.5;text-align:left}
.img{position:absolute;inset:120px 200px;border:6px dashed #999;display:flex;flex-direction:column;align-items:center;justify-content:center;font-size:90px;color:#777}
.img small{font-size:40px}
.em{color:var(--em)}
figcaption{font-size:13px;margin-top:8px;color:#444}
.flag{color:#b3261e;margin-top:4px}
.note{color:#777;margin-top:4px}
.review{background:#fff4f2;border:1px solid #f3c7c0;border-radius:8px;padding:12px 16px;font-size:14px}
.cues{font-size:13px;color:#555}
@media (max-width:600px){header{padding:14px 16px;position:static}header h1{font-size:17px}main{padding:12px 14px}.grid{gap:12px}section h2{margin:18px 0 8px}.card{padding:8px}}
"""

JS = """
function fit(){document.querySelectorAll('.frame').forEach(f=>{const s=f.firstElementChild;s.style.transform='scale('+(f.clientWidth/1920)+')'})}
addEventListener('resize',fit);addEventListener('load',fit);
document.querySelectorAll('.chip[data-t]').forEach(c=>c.onclick=()=>{c.classList.toggle('off');
 const off=[...document.querySelectorAll('.chip.off')].map(x=>x.dataset.t);
 document.querySelectorAll('.card').forEach(k=>{k.style.display=off.some(t=>k.classList.contains('t-'+t))?'none':''})});
"""


def _preview_css(theme: dict) -> str:
    """theme.json의 "preview" 블록으로 화면 모양을 바꿉니다 (성인예배: 회색 물결 배경, 제목 아래 가는 선, 아래쪽 회색 바)."""
    pv = theme.get("preview") or {}
    if pv.get("style") != "adult":
        return ""
    bg = pv.get("background", "#b5b7b4")
    tx, ty = pv.get("title_xy", [103, 204])
    bx, by = pv.get("body_xy", [96, 357])
    vt = theme.get("verse") or {}
    line_h = vt.get("line_height_px") or round(vt.get("font_size", 60) * 1.42, 1)
    waves = ("radial-gradient(70% 55% at 100% 112%, rgba(255,255,255,.34) 0 46%, rgba(255,255,255,0) 54%),"
             "radial-gradient(95% 40% at 100% 128%, rgba(255,255,255,.22) 0 60%, rgba(255,255,255,0) 66%),"
             "radial-gradient(34% 30% at -4% -6%, rgba(255,255,255,.36) 0 52%, rgba(255,255,255,0) 62%)")
    return f"""
body{{font-family:"NanumBarunGothic","Nanum Barun Gothic","Apple SD Gothic Neo","Malgun Gothic","Noto Sans KR",sans-serif}}
.bg-paper{{background:{waves},{bg}}}
.vtitle{{left:{tx}px;top:{ty}px;font-weight:400;color:var(--em);line-height:73px}}
.vbox{{left:{bx}px;top:{by}px;border-top:0;padding-top:5px;line-height:{line_h}px}}
.rule{{position:absolute;left:0;right:0;top:{pv.get("rule_y", 315)}px;height:3px;background:rgba(110,112,109,.55);box-shadow:0 2px 0 rgba(255,255,255,.35)}}
.bar{{top:{pv.get("bar_top", 824)}px;bottom:0;height:auto;background:{bg};border-top:6px solid var(--em)}}
.lt{{line-height:1.45}}
"""


def render(doc: dict, theme: dict) -> str:
    meta = doc["meta"]
    css = CSS % {"em": theme["colors"]["emphasis"], "txt": theme["colors"]["text"]} + _preview_css(theme)
    chips = "".join(f'<span class="chip" data-t="{esc(k)}">{esc(TYPE_LABEL.get(k, k))} {esc(v["pages"])}</span>'
                    for k, v in doc["summary"].items())
    review = ""
    if doc["review"]:
        items = "".join(f'<li><a href="#{esc(r["item"])}-1">{esc(r["item"])}</a> {esc(r["reason"])} <i>{esc(r["text"][:40])}</i></li>'
                        for r in doc["review"])
        review = f'<div class="review"><b>확인이 필요한 자막 {len(doc["review"])}개</b><ul>{items}</ul></div>'
    cues = ""
    if doc["cues"]:
        parts = [esc(c.get("text") or f'{c["slot"]} OFF') + f' ({c["source"]["page"]}쪽)' for c in doc["cues"]]
        cues = f'<p class="cues">진행 표시(자막 아님): {", ".join(parts)}</p>'
    sections = []
    for sec in doc["sections"]:
        cards = "".join(page_html(it, pg, i, theme)
                        for it in doc["items"] if it["section"] == sec["id"]
                        for i, pg in enumerate(it["pages"], 1))
        sections.append(f'<section><h2>{esc(sec["label"])}</h2><div class="grid">{cards}</div></section>')
    title = esc(meta.get("sermon_title") or meta.get("title_line") or "설교 자막")
    info = " · ".join(esc(x) for x in (meta.get("date"), meta.get("service"), meta.get("passage")) if x)
    return f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>자막 미리보기 - {title}</title>
<style>{css}</style></head><body>
<header><h1>{title}</h1><div class="meta">{info} · 원본: {esc(meta["source_file"])} · 테마: {esc(doc["theme"]["name"])} · 만든 시각 {esc(doc["generated_at"])}</div>
<div class="chips">{chips}</div></header>
<main>{review}{cues}{''.join(sections)}</main>
<script>{JS}</script></body></html>"""
