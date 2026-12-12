"""B단계: 표시 구간을 자막 유형으로 분류하고, 규격에 맞게 절/줄/페이지를 나눠 중간 결과(JSON용 dict)를 만든다."""
from __future__ import annotations

import re
from datetime import datetime

import bible
import textfit as tf
from extract import Mark

SCHEMA = "proauto.subtitles/v1"


# ---------------------------------------------------------------- 표시 구간 → 강조 정보가 붙은 글자 목록

def mark_chars(chars, cfg):
    """Char 목록 → [(글자, 강조)] (공백 정리 포함)."""
    emph_color = cfg["rules"]["emphasis_color"]
    out = []
    for ch in chars:
        c = " " if ch.c.isspace() else ch.c
        if c == " " and (not out or out[-1][0] == " "):
            continue
        out.append((c, ch.color == emph_color))
    # 공백은 앞뒤 글자가 모두 강조일 때만 강조로 둔다
    for i, (c, e) in enumerate(out):
        if c == " ":
            prev_e = out[i - 1][1] if i > 0 else False
            next_e = out[i + 1][1] if i + 1 < len(out) else False
            out[i] = (" ", prev_e and next_e)
    return tf.strip_chars(out)


def split_out_cues(mark: Mark, cfg):
    """밑줄 구간 안에 섞인 진행 표시([그림1 ON], 파란 (반주) 등)를 떼어낸다.

    반환: (남은 Char 목록, [cue dict])
    """
    chars = list(mark.chars)
    text = "".join(c.c for c in chars)
    cues, remove = [], set()
    for m in re.finditer(cfg["rules"]["image_cue_pattern"], text):
        cues.append({"kind": "image", "name": re.sub(r"\s+", "", m.group(1)), "state": m.group(2).upper()})
        remove.update(range(m.start(), m.end()))
    # 파란 괄호 짧은 글 = 진행 표시 (예: (반주))
    for m in re.finditer(r"\([^()]{1,%d}\)" % cfg["rules"]["note_cue_max_length"], text):
        seg = chars[m.start():m.end()]
        if all(c.color == "blue" for c in seg if not c.c.isspace()):
            cues.append({"kind": "note", "text": m.group(0)})
            remove.update(range(m.start(), m.end()))
    kept = [c for i, c in enumerate(chars) if i not in remove]
    return kept, cues


# ---------------------------------------------------------------- 유형별 레이아웃

def _gap(prev, cur, rule):
    """두 절 사이에 빈 줄을 넣을지. rule: always / never / non_consecutive (true/false도 받음)."""
    if prev is None:
        return 0
    if rule is True or rule == "always":
        return 1
    if rule == "non_consecutive":
        if cur["continued"] or prev["num"] is None or cur["num"] is None:
            return 0
        return 0 if cur["num"] == prev["num"] + 1 else 1
    return 0


def layout_verse(parsed, emph_chars, cfg, em):
    """성경구절 → 통자막 페이지 목록. emph_chars: 원래 구간의 강조 정보(강조 문구를 찾는 데 씀)."""
    vc = cfg["theme"]["verse"]
    font, box, max_rows = vc["font_size"], vc["box_width"], vc["max_rows"]
    rule = vc.get("blank_line_between_verses", "non_consecutive")
    cont_w = tf.width(tf.to_chars(vc.get("continuation_indent", "    ")), font, em)
    straight = vc.get("quote_style") == "straight"
    emphasis = [_straighten(p) if straight else p for p in _emphasis_phrases(emph_chars)]

    # 절마다 줄 나누기 (한 페이지보다 긴 절은 문장 단위로 쪼개 여러 덩어리로)
    blocks = []  # {"num", "continued", "lines"}
    for v in parsed["verses"]:
        prefix = vc["number_format"].format(num=v["num"]) if v["num"] is not None else ""
        first_w = box - tf.width(tf.to_chars(prefix), font, em)
        body = tf.to_chars(_straighten(v["text"]) if straight else v["text"], emphasis)
        lines = _wrap_verse(body, first_w, box - cont_w, font, em)
        if len(lines) <= max_rows:
            blocks.append({"num": v["num"], "continued": False, "lines": lines})
            continue
        chunk, first = [], True
        for sent in tf.split_sentences(body):
            cand = chunk + ([(" ", False)] if chunk else []) + sent
            fw = first_w if first else box - cont_w
            if chunk and len(_wrap_verse(cand, fw, box - cont_w, font, em)) > max_rows:
                blocks.append({"num": v["num"], "continued": not first, "lines": _wrap_verse(chunk, fw, box - cont_w, font, em)})
                chunk, first = list(sent), False
            else:
                chunk = cand
        if chunk:
            fw = first_w if first else box - cont_w
            blocks.append({"num": v["num"], "continued": not first, "lines": _wrap_verse(chunk, fw, box - cont_w, font, em)})

    pages, cur, rows = [], [], 0
    for blk in blocks:
        need = len(blk["lines"]) + _gap(cur[-1] if cur else None, blk, rule)
        if cur and rows + need > max_rows:
            pages.append(cur)
            cur, rows = [], 0
            need = len(blk["lines"])
        cur.append({"num": blk["num"], "continued": blk["continued"],
                    "lines": [tf.runs(l) for l in blk["lines"]],
                    "text": " ".join(tf.plain(l) for l in blk["lines"])})
        rows += need
    if cur:
        pages.append(cur)
    # 페이지 안에서 빈 줄을 넣을 자리를 표시 (C단계가 그대로 쓰도록)
    for page in pages:
        for i, v in enumerate(page):
            v["blank_before"] = bool(_gap(page[i - 1] if i else None, v, rule))
    return pages


def _straighten(text: str) -> str:
    """곧은 따옴표로: “ ” → ", ‘ ’ → ' (교회 자막의 성경구절 표기)."""
    return text.translate(str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'"}))


def _wrap_verse(body, first_w, cont_w, font, em):
    """첫 줄은 절 번호를 뺀 폭, 둘째 줄부터는 들여쓰기를 뺀 폭."""
    return tf.best_wrap(body, cont_w, font, em, first_max_px=first_w)


def _emphasis_phrases(chars):
    phrases, cur = [], []
    for c, e in chars:
        if e:
            cur.append(c)
        elif cur:
            phrases.append("".join(cur).strip())
            cur = []
    if cur:
        phrases.append("".join(cur).strip())
    return [p for p in phrases if p]


def layout_lower_third(chars, cfg, em):
    """하단자막 → 페이지 목록(각 페이지는 줄 목록). 넘치면 None(통자막으로 바꿔야 함)."""
    lc = cfg["theme"]["lower_third"]
    font, box, max_lines = lc["font_size"], lc["box_width"], lc["max_lines"]
    lines = tf.best_wrap(chars, box, font, em, ragged_last=True, max_lines=max_lines)
    if lines is not None:
        return [lines]
    if lc["max_pages"] >= 2:
        parts = tf.split_half(chars)
        if len(parts) == 2:
            pages = [tf.best_wrap(p, box, font, em, ragged_last=True, max_lines=max_lines) for p in parts]
            if all(p is not None for p in pages):
                return pages
    return None


def layout_full_screen(chars, cfg, em):
    fc = cfg["theme"]["full_text"]
    font, box, max_rows = fc["font_size"], fc["box_width"], fc["max_rows"]

    def wrap(x):
        return tf.best_wrap(x, box, font, em)

    lines = wrap(chars)
    if len(lines) <= max_rows:
        return [lines]
    pages, cur = [], []
    for sent in tf.split_sentences(chars):
        cand = cur + ([(" ", False)] if cur else []) + sent
        if cur and len(wrap(cand)) > max_rows:
            pages.append(wrap(cur))
            cur = list(sent)
        else:
            cur = cand
    if cur:
        lines = wrap(cur)
        while len(lines) > max_rows:  # 문장 하나가 한 페이지보다 긴 경우
            pages.append(lines[:max_rows])
            lines = lines[max_rows:]
        pages.append(lines)
    return pages


# ---------------------------------------------------------------- 전체 조립

def parse_title(full_text: str, pdf_title: str | None):
    """'261213_주일예배_요한복음 1:1-5_설교 제목' 형식의 제목을 나눈다.

    원고 첫 줄을 먼저 보고, 형식이 맞지 않으면 PDF 문서 제목을 본다.
    """
    candidates = [full_text.strip().split("\n", 1)[0].strip(), (pdf_title or "").strip()]
    first = next((c for c in candidates if re.match(r"^\d{6}_", c)), candidates[0] or candidates[1])
    parts = [p.strip() for p in first.split("_")]
    info = {"title_line": first, "date": None, "service": None, "passage": None, "sermon_title": None}
    if len(parts) >= 4 and re.fullmatch(r"\d{6}", parts[0]):
        info.update(date=parts[0], service=parts[1], sermon_title="_".join(parts[3:]))
    book, ch, ref = bible.parse_main_passage(first)
    if not ref:
        book, ch, ref = bible.parse_main_passage(full_text[:2000])
    info["passage"] = ref
    info["book"], info["chapter"] = book, ch
    return info


REVIEW_RED_ONLY = "밑줄 없이 빨간 글씨만 있는 부분입니다. 자막이 맞는지 확인해 주세요."
REVIEW_BAD_VERSE = "성경구절 표기로 보이지만 해석하지 못했습니다. 유형을 확인해 주세요."
NOTE_IMAGE = "이미지는 카톡/이메일로 받은 파일을 넣고, 빈 곳은 '스케일+블러'로 채웁니다."
NOTE_CONVERTED = "하단자막에 넣기엔 길어서 통자막으로 바꿨습니다."


class Builder:
    def __init__(self, cfg):
        self.cfg = cfg
        self.em = {k: v for k, v in cfg["char_em"].items() if not k.startswith("_")}
        tf.DEFAULT_WEIGHTS.update({k: v for k, v in cfg.get("line_break", {}).items() if not k.startswith("_")})
        self.sections, self.items, self.cues, self.review = [], [], [], []
        self.section = None

    # -- 묶음(대지)
    def new_section(self, label, kind="section"):
        sec = {"id": f"sec{len(self.sections) + 1}", "label": label, "kind": kind}
        self.sections.append(sec)
        self.section = sec

    # -- 자막 항목
    def add(self, kind, source, pages, text, **extra):
        item = {"id": f"i{len(self.items) + 1:03d}", "kind": kind, "section": self.section["id"],
                "source": source, "text": text}
        item.update({k: v for k, v in extra.items() if v is not None})
        item["pages"] = pages
        self.items.append(item)
        if item.get("needs_review"):
            self.review.append({"item": item["id"], "reason": item["review_reason"], "text": text})
        return item

    def add_verse(self, parsed, chars, source):
        pages = [{"verses": page} for page in layout_verse(parsed, chars, self.cfg, self.em)]
        ref = {"book": parsed.get("book"), "chapter": parsed.get("chapter"), "verses": parsed.get("verse_spec")}
        self.add("verse", source, pages, " ".join(f"{v['num']} {v['text']}" for v in parsed["verses"]),
                 title=parsed["reference"], reference=ref)

    def add_lower_third(self, chars, source, review=None):
        pages = layout_lower_third(chars, self.cfg, self.em)
        if pages is None:
            return self.add_full_text(chars, source, review=review, converted=True)
        self.add("lower_third", source, [{"lines": [tf.runs(l) for l in p]} for p in pages], tf.plain(chars),
                 needs_review=True if review else None, review_reason=review)

    def add_full_text(self, chars, source, review=None, converted=False):
        pages = layout_full_screen(chars, self.cfg, self.em)
        self.add("full_text", source, [{"lines": [tf.runs(l) for l in p]} for p in pages], tf.plain(chars),
                 needs_review=True if review else None, review_reason=review,
                 converted_from="lower_third" if converted else None, note=NOTE_CONVERTED if converted else None)

    def image_on(self, slot, source):
        self.add("image", source, [{"slot": slot}], f"[{slot}]",
                 image={"slot": slot, "file": None, "on": source, "off": None}, note=NOTE_IMAGE)

    def image_off(self, slot, source):
        for it in reversed(self.items):
            if it["kind"] == "image" and it["image"]["slot"] == slot and it["image"]["off"] is None:
                it["image"]["off"] = source
                return
        self.cues.append({"kind": "image_off", "slot": slot, "source": source})


def build(marks: list[Mark], full_text: str, cfg: dict, source: dict, pdf_title: str | None = None,
          passage_text: str | None = None) -> dict:
    sermon = parse_title(full_text, pdf_title)
    b = Builder(cfg)
    rules = cfg["rules"]

    # 0) 본문 봉독 (선택: 본문 텍스트 파일이 있을 때)
    if passage_text:
        b.new_section("본문 봉독", "reading")
        parsed = parse_passage_text(passage_text, sermon)
        b.add_verse(parsed, [], None)

    b.new_section("서론")
    title_seen = False

    for m in marks:
        src = {"page": m.page, "line": m.line}
        if m.kind == "highlight":
            t = m.text
            if not title_seen and ("_" in t or (sermon["title_line"] and t[:10] in sermon["title_line"])):
                title_seen = True
                continue
            b.new_section(t)
            if rules.get("heading_as_lower_third", True):   # 대지 제목도 하단자막으로 띄운다
                b.add_lower_third(mark_chars(m.chars, cfg), src)
            continue

        kept, cues = split_out_cues(m, cfg)
        for cue in cues:
            if cue["kind"] == "image" and rules.get("emit_image_slots", True):
                (b.image_on if cue["state"] == "ON" else b.image_off)(cue["name"], src)
            elif cue["kind"] == "image":
                b.cues.append({"kind": "image_" + cue["state"].lower(), "slot": cue["name"], "source": src})
            else:
                b.cues.append({"kind": "note", "text": cue["text"], "source": src})
        if not kept:
            continue
        chars = mark_chars(kept, cfg)
        text = tf.plain(chars)
        if not text.strip():
            continue
        main_color = _main_color(kept)
        no_emph = [(c, False) for c, _ in chars]

        if m.kind == "color":
            # 밑줄 없이 색만 있는 글: 파랑은 통자막, 빨강 단독은 확인 필요
            if main_color == "blue" and rules["blue_means"] == "full_text":
                b.add_full_text(no_emph, src)
            elif main_color == "red":
                if len(text) <= rules["note_cue_max_length"]:
                    b.cues.append({"kind": "note", "text": text, "source": src})
                else:
                    b.add_lower_third(no_emph, src, review=REVIEW_RED_ONLY)
            continue

        # 밑줄 구간
        parsed = bible.parse_verse_block(text, sermon["book"], sermon["chapter"])
        if parsed:
            b.add_verse(parsed, chars, src)
        elif re.match(r"^\([^)]*절\)", text):
            b.add_lower_third(chars, src, review=REVIEW_BAD_VERSE)
        elif main_color == "blue" and rules["blue_means"] == "full_text":
            b.add_full_text(no_emph, src)
        else:
            b.add_lower_third(chars, src)

    used = {it["section"] for it in b.items}
    theme = cfg["theme"]
    return {
        "schema": SCHEMA,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "meta": {
            "date": sermon["date"], "service": sermon["service"], "sermon_title": sermon["sermon_title"],
            "passage": sermon["passage"], "title_line": sermon["title_line"],
            "source_file": source["file"], "source_pages": source["pages"],
        },
        "theme": {"file": cfg.get("theme_file", "theme.json"), "name": theme.get("name")},
        "sections": [s for s in b.sections if s["id"] in used],
        "items": b.items,
        "cues": b.cues,
        "review": b.review,
        "summary": _summary(b.items),
    }


def _main_color(chars):
    cols = [c.color for c in chars if not c.c.isspace()]
    return max(set(cols), key=cols.count) if cols else "black"


def _summary(items):
    out = {}
    for it in items:
        s = out.setdefault(it["kind"], {"items": 0, "pages": 0})
        s["items"] += 1
        s["pages"] += max(1, len(it["pages"]))
    return out


def parse_passage_text(text: str, sermon: dict):
    """본문 봉독용 텍스트 파일: 한 줄에 한 절, '1 소년 사무엘은...' 또는 '1. 소년...' 형식."""
    verses = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        m = re.match(r"^(\d+)\s*[.:)]?\s*(.+)$", line)
        if m:
            verses.append({"num": int(m.group(1)), "text": m.group(2).strip()})
        elif verses:
            verses[-1]["text"] += " " + line
    ref = sermon.get("passage") or ""
    book, ch, _ = bible.parse_main_passage(ref)
    spec = ref.split(":", 1)[1] if ":" in ref else None
    return {"reference": ref, "book": book, "chapter": ch, "verse_spec": spec, "verses": verses}
