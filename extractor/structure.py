"""B단계: 표시 구간을 자막 유형으로 분류하고, 규격에 맞게 절/줄/페이지를 나눠 중간 결과(JSON용 dict)를 만든다."""
from __future__ import annotations

import math
import re
from datetime import datetime

import bible
import textfit as tf
from extract import Mark

SCHEMA = "proauto.subtitles/v1"


# ---------------------------------------------------------------- 표시 구간 → 강조 정보가 붙은 글자 목록

def _emph_test(cfg):
    """글자가 강조인지 판별하는 함수. 기본: 밑줄 구간 안의 빨간 글씨 / 성인예배: 빨간 글씨 안의 밑줄."""
    rules = cfg["rules"]
    if rules.get("emphasis_by") == "underline":
        return lambda ch: bool(ch.underline)
    emph_color = rules["emphasis_color"]
    return lambda ch: ch.color == emph_color


def mark_chars(chars, cfg):
    """Char 목록 → [(글자, 강조)] (줄바꿈 없는 한 줄 공백 정리)."""
    is_emph = _emph_test(cfg)
    out = []
    for ch in chars:
        c = " " if ch.c.isspace() else ch.c
        if c == " " and (not out or out[-1][0] == " "):
            continue
        out.append((c, is_emph(ch)))
    return _fix_space_emph(tf.strip_chars(out))


_CITATION_THEN_QUOTE_RE = re.compile(r"(\([^()\n]{2,20}\))\s+(?=[“\"‘'])")
_TRAILING_AUTHOR_RE = re.compile(r"(?<=[.?!।”\"’'])\s+(?=<[^<>\n]{1,25}>$)")


def _split_quote_segments(line_chars: list[tuple[str, bool]]) -> list[list[tuple[str, bool]]]:
    """파란 통자막 한 줄 안에 '(요 1:1) “인용문...”'나 '...인용문 끝.” <저자 이름>'이
    이어져 있으면 인용 단위와 출처(<저자>) 줄을 나눈다."""
    text = tf.plain(line_chars)
    cuts = [m.end(1) for m in _CITATION_THEN_QUOTE_RE.finditer(text)]
    cuts += [m.start() for m in _TRAILING_AUTHOR_RE.finditer(text)]
    if not cuts:
        return [line_chars]
    cuts = sorted(set(cuts))
    out, s = [], 0
    for e in cuts:
        seg = _fix_space_emph(tf.strip_chars(line_chars[s:e]))
        if seg:
            out.append(seg)
        s = e
    tail = _fix_space_emph(tf.strip_chars(line_chars[s:]))
    if tail:
        out.append(tail)
    return out or [line_chars]


def mark_lines_chars(chars, cfg) -> list[list[tuple[str, bool]]]:
    """강제 줄바꿈('\\n')을 기준으로 나눈 [(글자, 강조)] 줄 목록 (파란 통자막 조판용)."""
    is_emph = _emph_test(cfg)
    lines, cur = [], []
    for ch in chars:
        if ch.c == "\n":
            cleaned = _fix_space_emph(tf.strip_chars(cur))
            if cleaned:
                lines.extend(_split_quote_segments(cleaned))
            cur = []
            continue
        c = " " if ch.c.isspace() else ch.c
        if c == " " and (not cur or cur[-1][0] == " "):
            continue
        cur.append((c, is_emph(ch)))
    cleaned = _fix_space_emph(tf.strip_chars(cur))
    if cleaned:
        lines.extend(_split_quote_segments(cleaned))
    return lines


def _fix_space_emph(out):
    # 공백은 앞뒤 글자가 모두 강조일 때만 강조로 둔다
    out = list(out)
    for i, (c, _) in enumerate(out):
        if c == " ":
            prev_e = out[i - 1][1] if i > 0 else False
            next_e = out[i + 1][1] if i + 1 < len(out) else False
            out[i] = (" ", prev_e and next_e)
    return out


def split_out_cues(mark: Mark, cfg):
    """구간 안에 섞인 진행 표시([그림1 ON], (그림2,3 OFF), [지도 ON], 파란 (반주) 등)를 떼어낸다.

    반환: (남은 Char 목록, [cue dict])
    """
    chars = list(mark.chars)
    text = "".join(c.c for c in chars)
    cues, remove = [], set()
    for m in re.finditer(cfg["rules"]["image_cue_pattern"], text, flags=re.IGNORECASE):
        raw_name = m.group(1) or m.group(3) or "그림"
        raw_state = m.group(2) or m.group(4) or "ON"
        cues.append({"kind": "image", "name": re.sub(r"\s+", "", raw_name), "state": raw_state.upper()})
        remove.update(range(m.start(), m.end()))

    # 파란 괄호 짧은 글 = 진행 표시 (예: (반주)).
    # 단, (롬 3:24)/(삿 17:6) 같은 성경 출처 괄호이거나 파란 통자막 본문 안의 괄호는 떼어내지 않는다.
    non_removed_cols = [c.color for i, c in enumerate(chars) if i not in remove and not c.c.isspace()]
    mark_is_blue = bool(non_removed_cols) and non_removed_cols.count("blue") * 2 >= len(non_removed_cols)

    for m in re.finditer(r"\([^()\n]{1,%d}\)" % cfg["rules"]["note_cue_max_length"], text):
        if any(i in remove for i in range(m.start(), m.end())):
            continue
        token = m.group(0)
        if bible.is_parenthetical_citation(token):
            continue
        seg = chars[m.start():m.end()]
        if not all(c.color == "blue" for c in seg if not c.c.isspace()):
            continue
        # 구간 전체가 '(반주)' 같은 단독 파란 괄호이거나, 검정/빨강 본문 안에 끼어든 파란 진행 표시만 분리
        rest_nonspace = [c for i, c in enumerate(chars)
                         if i not in remove and not (m.start() <= i < m.end()) and not c.c.isspace()]
        if not rest_nonspace or not mark_is_blue:
            cues.append({"kind": "note", "text": token})
            remove.update(range(m.start(), m.end()))

    kept = [c for i, c in enumerate(chars) if i not in remove]
    return kept, cues


# ---------------------------------------------------------------- 유형별 레이아웃

def _gap(prev, cur, rule):
    """두 절 사이에 빈 줄을 넣을지. rule: always / never / non_consecutive (true/false도 받음)."""
    if prev is None:
        return 0
    if rule is True or rule == "always":
        return 0 if cur["continued"] else 1
    if rule == "non_consecutive":
        pn, cn = bible.verse_num_int(prev["num"]), bible.verse_num_int(cur["num"])
        if cur["continued"] or pn is None or cn is None:
            return 0
        return 0 if cn == pn + 1 else 1
    return 0


def layout_verse(parsed, emph_chars, cfg, em):
    """성경구절 → 통자막 페이지 목록. emph_chars: 원래 구간의 강조 정보(강조 문구를 찾는 데 씀)."""
    vc = cfg["theme"]["verse"]
    font, box, max_rows = vc["font_size"], vc["box_width"], vc["max_rows"]
    rule = vc.get("blank_line_between_verses", "always")
    indent_rule = vc.get("continuation_indent", "    ")
    straight = vc.get("quote_style") == "straight"
    emphasis = [_straighten(p) if straight else p for p in _emphasis_phrases(emph_chars)]

    # 절마다 줄 나누기 (한 페이지보다 긴 절은 문장 단위로 쪼개 여러 덩어리로)
    blocks = []  # {"num", "continued", "lines"}
    for v in parsed["verses"]:
        prefix = vc["number_format"].format(num=v["num"]) if v["num"] is not None else ""
        indent = auto_indent(prefix, em) if indent_rule == "auto" else indent_rule
        cont_w = tf.width(tf.to_chars(indent), font, em)
        first_w = box - tf.width(tf.to_chars(prefix), font, em)
        body = tf.to_chars(_straighten(v["text"]) if straight else v["text"], emphasis)
        lines = _wrap_verse(body, first_w, box - cont_w, font, em)
        if len(lines) <= max_rows:
            blocks.append({"num": v["num"], "continued": False, "lines": lines, "indent": indent})
            continue
        chunk, first = [], True
        for sent in tf.split_sentences(body):
            cand = chunk + ([(" ", False)] if chunk else []) + sent
            fw = first_w if first else box - cont_w
            if chunk and len(_wrap_verse(cand, fw, box - cont_w, font, em)) > max_rows:
                blocks.append({"num": v["num"], "continued": not first, "indent": indent,
                           "lines": _wrap_verse(chunk, fw, box - cont_w, font, em)})
                chunk, first = list(sent), False
            else:
                chunk = cand
        if chunk:
            fw = first_w if first else box - cont_w
            blocks.append({"num": v["num"], "continued": not first, "indent": indent,
                           "lines": _wrap_verse(chunk, fw, box - cont_w, font, em)})

    pages, cur, rows = [], [], 0
    for blk in blocks:
        need = len(blk["lines"]) + _gap(cur[-1] if cur else None, blk, rule)
        if cur and rows + need > max_rows:
            pages.append(cur)
            cur, rows = [], 0
            need = len(blk["lines"])
        entry = {"num": blk["num"], "continued": blk["continued"],
                 "lines": [tf.runs(l) for l in blk["lines"]],
                 "text": " ".join(tf.plain(l) for l in blk["lines"])}
        if indent_rule == "auto":
            entry["indent"] = blk["indent"]
        cur.append(entry)
        rows += need
    if cur:
        pages.append(cur)
    # 페이지 안에서 빈 줄을 넣을 자리를 표시 (C단계가 그대로 쓰도록)
    for page in pages:
        for i, v in enumerate(page):
            v["blank_before"] = bool(_gap(page[i - 1] if i else None, v, rule))
    return pages


def auto_indent(prefix: str, em: dict) -> str:
    """둘째 줄 들여쓰기를 절 번호('2. ', '10. ') 폭에 가장 가까운 공백 수로."""
    if not prefix:
        return ""
    w = sum(tf.char_em(c, em) for c in prefix)
    return " " * max(1, math.floor(w / tf.char_em(" ", em) + 0.5))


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


# 한 줄 안에 나열된 번호 항목 분리: "1. ... 2. ...", "(1) ... (2) ...", "첫째, ... 둘째, ..."
_INLINE_LIST_SPLIT_RE = [
    re.compile(r"(?:^|(?<=\s))(?=\d+\.\s+\S)"),
    re.compile(r"(?:^|(?<=\s))(?=\(\d+\)\s*\S)"),
    re.compile(r"(?:^|(?<=\s))(?=(?:첫|둘|셋|넷|다섯)째,\s*\S)"),
]


def _split_inline_list(chars) -> list[list[tuple[str, bool]]] | None:
    """한 줄로 이어진 2개 이상의 번호 목록을 항목별 줄로 나눈다. 해당하지 않으면 None."""
    text = tf.plain(chars)
    for rx in _INLINE_LIST_SPLIT_RE:
        starts = [m.start() for m in rx.finditer(text)]
        if len(starts) < 2:
            continue
        segments = []
        if starts[0] > 0:
            head = tf.strip_chars(chars[:starts[0]])
            if head:
                segments.append(head)
        for i, st in enumerate(starts):
            en = starts[i + 1] if i + 1 < len(starts) else len(chars)
            seg = tf.strip_chars(chars[st:en])
            if seg:
                segments.append(seg)
        if len(segments) >= 2:
            return segments
    return None


def layout_lower_third(chars, cfg, em):
    """하단자막 → 페이지 목록(각 페이지는 줄 목록). 넘치면 None(통자막으로 바꿔야 함)."""
    lc = cfg["theme"]["lower_third"]
    font, box, max_lines = lc["font_size"], lc["box_width"], lc["max_lines"]

    # 한 줄로 다 들어가는 짧은 나열(예: "1. 첫째 항목 2. 둘째 항목 3. 셋째 항목")은 한 줄 하단자막 유지
    if tf.width(chars, font, em) <= box:
        return [[chars]]

    # 한 줄을 넘기는 번호 목록: 2개 항목이고 각각 한 줄에 들어가면 2줄 하단자막, 3줄 이상이면 통자막(None 반환)
    list_items = _split_inline_list(chars)
    if list_items is not None:
        if len(list_items) <= max_lines and all(tf.width(it, font, em) <= box for it in list_items):
            return [list_items]
        if len(list_items) > max_lines:
            return None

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


def layout_full_screen(chars_or_lines, cfg, em):
    """통자막 레이아웃. 강제 개행된 줄 목록(list[list[(c,em)]])이나 단일 글자 목록을 모두 받는다."""
    fc = cfg["theme"]["full_text"]
    font, box, max_rows = fc["font_size"], fc["box_width"], fc["max_rows"]
    centered = fc.get("alignment", "center") == "center"

    def wrap(x):
        return tf.best_wrap(x, box, font, em, ragged_last=centered)

    if chars_or_lines and isinstance(chars_or_lines[0], list):
        explicit_lines = chars_or_lines
    else:
        list_items = _split_inline_list(chars_or_lines)
        explicit_lines = list_items if list_items is not None else [chars_or_lines]

    if len(explicit_lines) > 1:
        # 원고의 명시적 줄바꿈이나 번호 항목 단위로 각각 줄바꿈한 뒤 max_rows씩 페이지를 나눈다
        wrapped_groups = [wrap(seg) for seg in explicit_lines if seg]
        total_rows = sum(len(g) for g in wrapped_groups)
        if total_rows <= max_rows:
            return [[ln for g in wrapped_groups for ln in g]]
        pages, cur = [], []
        for g in wrapped_groups:
            if cur and len(cur) + len(g) > max_rows:
                pages.append(cur)
                cur = []
            if len(g) <= max_rows:
                cur.extend(g)
            else:
                for ln in g:
                    cur.append(ln)
                    if len(cur) >= max_rows:
                        pages.append(cur)
                        cur = []
        if cur:
            pages.append(cur)
        return pages

    chars = explicit_lines[0] if explicit_lines else []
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
        self._last_verse_ctx = None  # (para_id, parsed_dict, emph_chars)

    # -- 묶음(대지)
    def new_section(self, label, kind="section"):
        sec = {"id": f"sec{len(self.sections) + 1}", "label": label, "kind": kind}
        self.sections.append(sec)
        self.section = sec
        self._last_verse_ctx = None

    # -- 자막 항목
    def add(self, kind, source, pages, text, **extra):
        if kind != "verse":
            self._last_verse_ctx = None
        item = {"id": f"i{len(self.items) + 1:03d}", "kind": kind, "section": self.section["id"],
                "source": source, "text": text}
        item.update({k: v for k, v in extra.items() if v is not None})
        item["pages"] = pages
        self.items.append(item)
        if item.get("needs_review"):
            self.review.append({"item": item["id"], "reason": item["review_reason"], "text": text})
        return item

    def add_verse(self, parsed, chars, source, para_id=None):
        # 같은 문단 안에서 빈 줄 없이 바로 이어진 같은 책·장의 구절(예: 사사기 9:23a + 56 + 57a)은 한 항목으로 합친다
        if (
            para_id is not None and self._last_verse_ctx is not None and self.items
            and self.items[-1]["kind"] == "verse"
        ):
            prev_pid, prev_parsed, prev_chars = self._last_verse_ctx
            if (
                prev_pid == para_id
                and prev_parsed.get("book") == parsed.get("book")
                and prev_parsed.get("chapter") == parsed.get("chapter")
            ):
                merged = bible.merge_verse_blocks(prev_parsed, parsed)
                merged_chars = prev_chars + [(" ", False)] + chars
                pages = [{"verses": page} for page in layout_verse(merged, merged_chars, self.cfg, self.em)]
                last = self.items[-1]
                last["title"] = merged["reference"]
                last["reference"] = {
                    "book": merged.get("book"), "chapter": merged.get("chapter"), "verses": merged.get("verse_spec")
                }
                last["text"] = " ".join(f"{v['num']} {v['text']}" for v in merged["verses"])
                last["pages"] = pages
                self._last_verse_ctx = (para_id, merged, merged_chars)
                return last

        pages = [{"verses": page} for page in layout_verse(parsed, chars, self.cfg, self.em)]
        ref = {"book": parsed.get("book"), "chapter": parsed.get("chapter"), "verses": parsed.get("verse_spec")}
        it = self.add("verse", source, pages, " ".join(f"{v['num']} {v['text']}" for v in parsed["verses"]),
                      title=parsed["reference"], reference=ref)
        self._last_verse_ctx = (para_id, parsed, list(chars))
        return it

    def add_lower_third(self, chars, source, review=None):
        pages = layout_lower_third(chars, self.cfg, self.em)
        if pages is None:
            return self.add_full_text(chars, source, review=review, converted=True)
        self.add("lower_third", source, [{"lines": [tf.runs(l) for l in p]} for p in pages], tf.plain(chars),
                 needs_review=True if review else None, review_reason=review)

    def add_full_text(self, chars_or_lines, source, review=None, converted=False):
        pages = layout_full_screen(chars_or_lines, self.cfg, self.em)
        if chars_or_lines and isinstance(chars_or_lines[0], list):
            flat_text = " ".join(tf.plain(ln) for ln in chars_or_lines)
        else:
            flat_text = tf.plain(chars_or_lines)
        self.add("full_text", source, [{"lines": [tf.runs(l) for l in p]} for p in pages], flat_text,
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
    if cfg["rules"].get("mode") == "adult":
        return build_adult(marks, full_text, cfg, source, pdf_title, passage_text)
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
    image_on_lines: set[tuple[int, int]] = set()

    for m in marks:
        src = {"page": m.page, "line": m.line}
        if m.kind == "highlight":
            t = m.text
            if not title_seen and ("_" in t or (sermon["title_line"] and t[:10] in sermon["title_line"])):
                title_seen = True
                continue
            b.new_section(t)
            # '[그림1] #1. ...'처럼 같은 줄 바로 앞에 이미지 큐가 붙은 대지는 이미지 자체가 타이틀 슬라이드이므로 중복 하단자막 생략
            if rules.get("heading_as_lower_third", True) and (m.page, m.line) not in image_on_lines:
                b.add_lower_third(mark_chars(m.chars, cfg), src)
            continue

        kept, cues = split_out_cues(m, cfg)
        for cue in cues:
            if cue["kind"] == "image":
                if cue["state"] == "ON":
                    image_on_lines.add((m.page, m.line))
                if rules.get("emit_image_slots", True):
                    (b.image_on if cue["state"] == "ON" else b.image_off)(cue["name"], src)
                else:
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
            # 밑줄 없이 색만 있는 글: 파랑(중간에 섞인 빨강 강조 포함)은 통자막, 빨강 단독은 확인 필요
            if main_color == "blue" and rules["blue_means"] == "full_text":
                b.add_full_text(mark_lines_chars(kept, cfg), src)
            elif main_color == "red":
                if len(text) <= rules["note_cue_max_length"]:
                    b.cues.append({"kind": "note", "text": text, "source": src})
                else:
                    b.add_lower_third(no_emph, src, review=REVIEW_RED_ONLY)
            continue

        # 밑줄 구간: 파란색으로 칠해진 밑줄 구간은 성경구절 모음이어도 작성자 의도대로 통자막(빨간 강조 유지)으로 처리
        if main_color == "blue" and rules["blue_means"] == "full_text":
            b.add_full_text(mark_lines_chars(kept, cfg), src)
            continue

        parsed = bible.parse_verse_block(text, sermon["book"], sermon["chapter"])
        if parsed:
            b.add_verse(parsed, chars, src, para_id=m.para_id)
        elif re.match(r"^\([^)]*절\)", text):
            b.add_lower_third(chars, src, review=REVIEW_BAD_VERSE)
        else:
            b.add_lower_third(chars, src)

    return _assemble(b, sermon, cfg, source)


def _assemble(b: "Builder", sermon: dict, cfg: dict, source: dict, extra_meta: dict | None = None) -> dict:
    used = {it["section"] for it in b.items}
    theme = cfg["theme"]
    meta = {
        "date": sermon["date"], "service": sermon["service"], "sermon_title": sermon["sermon_title"],
        "passage": sermon["passage"], "title_line": sermon["title_line"],
        "source_file": source["file"], "source_pages": source["pages"],
    }
    meta.update(extra_meta or {})
    return {
        "schema": SCHEMA,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "meta": meta,
        "theme": {"file": cfg.get("theme_file", "theme.json"), "name": theme.get("name")},
        "sections": [s for s in b.sections if s["id"] in used],
        "items": b.items,
        "cues": b.cues,
        "review": b.review,
        "summary": _summary(b.items),
    }


def _main_color(chars):
    cols = [c.color for c in chars if not c.c.isspace()]
    if not cols:
        return "black"
    # 파란 통자막 안에 빨간 강조가 절반 이상 섞인 경우도 검정 글자가 전혀 없고 파란 글자가 있으면 파란 통자막으로 본다
    if "blue" in cols and "black" not in cols:
        return "blue"
    return max(set(cols), key=cols.count)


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
        m = re.match(r"^(\d+[ab]?)\s*[.:)]?\s*(.+)$", line)
        if m:
            tok = m.group(1)
            vnum = int(tok) if tok.isdigit() else tok
            verses.append({"num": vnum, "text": m.group(2).strip()})
        elif verses:
            verses[-1]["text"] += " " + line
    ref = sermon.get("passage") or ""
    book, ch, _ = bible.parse_main_passage(ref)
    spec = ref.split(":", 1)[1].replace(" ", "") if ":" in ref else None
    return {"reference": ref, "book": book, "chapter": ch, "verse_spec": spec, "verses": verses}


# ---------------------------------------------------------------- 성인예배 원고
# 빨간 글씨가 모두 자막이다. 빨간 글씨 안의 밑줄은 강조색. 검은 밑줄은 자막이 아니다(추출 단계에서 빠짐).
# - '[롬5:1-2, 우리말성경]' 머리로 시작하거나 줄 첫머리가 절 번호('3 가나다 …')인 덩어리 → 성경구절 통자막
# - 그 밖의 빨간 글씨: 하단자막 한 장(2줄)에 들어가면 하단자막, 넘치면 통자막
# - '첫째, …' 같은 대지 제목은 하단자막이면서 새 묶음(대지)의 시작

_ORDINAL_HEAD_RE = re.compile(r"^(?:첫|둘|셋|넷|다섯|여섯|일곱|여덟|아홉|열)\s*째\s*[,.:]?\s*\S")
REVIEW_OUT_OF_PASSAGE = "절 번호로 시작하지만 오늘 본문 범위 밖의 절입니다. 성경구절(책·장)이 맞는지 확인해 주세요."


def parse_title_adult(full_text: str, pdf_title: str | None) -> dict:
    """성인예배 원고 머리: '2026.01.04. 주일예배 설교' / '제목: …' / '본문: 요1:1-5'."""
    info = parse_title(full_text, pdf_title)
    head = full_text[:3000]
    m = re.search(r"본문\s*[:：]\s*([^\n]+)", head)
    if m:
        book, ch, ref = bible.parse_main_passage(m.group(1))
        if ref:
            info.update(passage=ref, book=book, chapter=ch)
    m = re.search(r"제목\s*[:：]\s*(.+?)\s*(?=본문\s*[:：]|\n|$)", head)
    if m and not info.get("sermon_title"):
        info["sermon_title"] = m.group(1).strip()
    dm = re.search(r"(20\d{2})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})\s*[.일]?\s*([가-힣]*예배)?", head[:500])
    if dm:
        info["date"] = info.get("date") or f"{int(dm[1]) % 100:02d}{int(dm[2]):02d}{int(dm[3]):02d}"
        info["service"] = info.get("service") or dm[4]
        if not re.match(r"^\d{6}_", info["title_line"] or ""):
            line = next((ln for ln in head.split("\n") if dm.group(0) in ln), dm.group(0))
            info["title_line"] = line.strip()
    return info


def _extend_emphasis_to_punct(chars: list[tuple[str, bool]]) -> list[tuple[str, bool]]:
    """밑줄 바로 뒤에 붙은 마침표·물음표·느낌표는 강조에 포함 (교회 자막처럼 '섬기라.'까지 강조)."""
    out = list(chars)
    for i in range(1, len(out)):
        c, e = out[i]
        if not e and c in ".!?" and out[i - 1][1] and out[i - 1][0] != " ":
            out[i] = (c, True)
    return out


def _char_lines(chars) -> list[list]:
    """Char 목록을 강제 줄바꿈('\\n') 단위 줄 목록으로."""
    lines, cur = [], []
    for ch in chars:
        if ch.c == "\n":
            lines.append(cur)
            cur = []
        else:
            cur.append(ch)
    lines.append(cur)
    return [ln for ln in lines if "".join(c.c for c in ln).strip()]


def _adult_blocks(lines: list[list], allow_numbers: bool, max_num: int) -> list[tuple[str, list[list]]]:
    """줄 목록 → [(종류, 줄 목록)]. 종류: verse(구절 머리 또는 절 번호로 시작) / text."""
    blocks: list[list] = []
    for ln in lines:
        t = "".join(c.c for c in ln).strip()
        if bible.cite_head(t):
            blocks.append(["verse", [ln]])
        elif allow_numbers and bible.verse_line_number(t, max_num) is not None:
            if blocks and blocks[-1][0] == "verse":
                blocks[-1][1].append(ln)
            else:
                blocks.append(["verse", [ln]])
        elif blocks:
            blocks[-1][1].append(ln)       # 앞 절이 강제 줄바꿈으로 이어진 줄(시편 등) 또는 여러 줄 글
        else:
            blocks.append(["text", [ln]])
    return [(k, v) for k, v in blocks]


def _join_lines(line_chars: list[list[tuple[str, bool]]]) -> list[tuple[str, bool]]:
    out: list[tuple[str, bool]] = []
    for lc in line_chars:
        if out:
            out.append((" ", False))
        out.extend(lc)
    return _fix_space_emph(out)


def build_adult(marks: list[Mark], full_text: str, cfg: dict, source: dict, pdf_title: str | None = None,
                passage_text: str | None = None) -> dict:
    sermon = parse_title_adult(full_text, pdf_title)
    b = Builder(cfg)
    rules = cfg["rules"]
    max_num = int(rules.get("max_verse_number", 176))
    main_nums = bible.passage_verse_numbers(sermon["passage"])

    if passage_text:
        b.new_section("본문 봉독", "reading")
        b.add_verse(parse_passage_text(passage_text, sermon), [], None)

    b.new_section("서론")
    title_seen = False
    image_on_lines: set[tuple[int, int]] = set()

    for m in marks:
        src = {"page": m.page, "line": m.line}
        if m.kind == "highlight":
            t = m.text
            if not title_seen and ("_" in t or (sermon["title_line"] and t[:10] in sermon["title_line"])):
                title_seen = True
                continue
            b.new_section(t)
            if rules.get("heading_as_lower_third", True) and (m.page, m.line) not in image_on_lines:
                b.add_lower_third(mark_chars(m.chars, cfg), src)
            continue

        kept, cues = split_out_cues(m, cfg)
        for cue in cues:
            if cue["kind"] == "image":
                if cue["state"] == "ON":
                    image_on_lines.add((m.page, m.line))
                if rules.get("emit_image_slots", True):
                    (b.image_on if cue["state"] == "ON" else b.image_off)(cue["name"], src)
                else:
                    b.cues.append({"kind": "image_" + cue["state"].lower(), "slot": cue["name"], "source": src})
            else:
                b.cues.append({"kind": "note", "text": cue["text"], "source": src})
        if not kept or not "".join(c.c for c in kept).strip():
            continue

        if _main_color(kept) == "blue":
            if rules["blue_means"] == "full_text":
                b.add_full_text(mark_lines_chars(kept, cfg), src)
            continue

        for kind, lines in _adult_blocks(_char_lines(kept), sermon["book"] is not None, max_num):
            line_chars = [_extend_emphasis_to_punct(lc) for lc in (mark_chars(ln, cfg) for ln in lines) if lc]
            if not line_chars:
                continue
            joined = _join_lines(line_chars)
            if kind == "verse":
                parsed = bible.parse_numbered_verses([tf.plain(lc) for lc in line_chars],
                                                     sermon["book"], sermon["chapter"], max_num)
                if parsed:
                    item = b.add_verse(parsed, joined, src)
                    first = bible.verse_num_int(parsed["verses"][0]["num"])
                    if not parsed.get("cited") and main_nums and first not in main_nums:
                        item["needs_review"] = True
                        item["review_reason"] = REVIEW_OUT_OF_PASSAGE
                        b.review.append({"item": item["id"], "reason": REVIEW_OUT_OF_PASSAGE, "text": item["text"]})
                    continue
            text = tf.plain(joined)
            if not re.search(r"[0-9A-Za-z가-힣]", text):
                continue
            if (len(text) <= rules["note_cue_max_length"] and re.fullmatch(r"\([^()]*\)", text)
                    and not bible.is_parenthetical_citation(text)):
                b.cues.append({"kind": "note", "text": text, "source": src})   # '(기도)' 같은 진행 표시
                continue
            if _ORDINAL_HEAD_RE.match(text):
                b.new_section(text)
            pages = layout_lower_third(joined, cfg, b.em)
            if pages is not None:
                b.add("lower_third", src, [{"lines": [tf.runs(l) for l in pg]} for pg in pages], text)
            else:
                b.add_full_text(line_chars if len(line_chars) > 1 else joined, src)

    return _assemble(b, sermon, cfg, source, extra_meta={"mode": "adult"})
