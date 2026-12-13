"""성경 책 이름과 약어, 그리고 '(요한복음 1장 1절, 14절)', '(롬 3:24)', '(시 116:12-14, 개역개정)', '(사사기 9장 23a절)' 같은 구절 표기 해석."""
from __future__ import annotations

import re

# (정식 이름, 약어들)
BOOKS = [
    ("창세기", ["창"]), ("출애굽기", ["출"]), ("레위기", ["레"]), ("민수기", ["민"]), ("신명기", ["신"]),
    ("여호수아", ["수"]), ("사사기", ["삿"]), ("룻기", ["룻"]), ("사무엘상", ["삼상"]), ("사무엘하", ["삼하"]),
    ("열왕기상", ["왕상"]), ("열왕기하", ["왕하"]), ("역대상", ["대상"]), ("역대하", ["대하"]), ("에스라", ["스"]),
    ("느헤미야", ["느"]), ("에스더", ["에"]), ("욥기", ["욥"]), ("시편", ["시"]), ("잠언", ["잠"]),
    ("전도서", ["전"]), ("아가", ["아"]), ("이사야", ["사"]), ("예레미야", ["렘"]), ("예레미야애가", ["애"]),
    ("에스겔", ["겔"]), ("다니엘", ["단"]), ("호세아", ["호"]), ("요엘", ["욜"]), ("아모스", ["암"]),
    ("오바댜", ["옵"]), ("요나", ["욘"]), ("미가", ["미"]), ("나훔", ["나"]), ("하박국", ["합"]),
    ("스바냐", ["습"]), ("학개", ["학"]), ("스가랴", ["슥"]), ("말라기", ["말"]),
    ("마태복음", ["마", "마태"]), ("마가복음", ["막", "마가"]), ("누가복음", ["눅", "누가"]), ("요한복음", ["요", "요한"]),
    ("사도행전", ["행"]), ("로마서", ["롬"]), ("고린도전서", ["고전"]), ("고린도후서", ["고후"]), ("갈라디아서", ["갈"]),
    ("에베소서", ["엡"]), ("빌립보서", ["빌"]), ("골로새서", ["골"]), ("데살로니가전서", ["살전"]),
    ("데살로니가후서", ["살후"]), ("디모데전서", ["딤전"]), ("디모데후서", ["딤후"]), ("디도서", ["딛"]),
    ("빌레몬서", ["몬"]), ("히브리서", ["히"]), ("야고보서", ["약"]), ("베드로전서", ["벧전"]), ("베드로후서", ["벧후"]),
    ("요한일서", ["요일"]), ("요한이서", ["요이"]), ("요한삼서", ["요삼"]), ("유다서", ["유"]), ("요한계시록", ["계", "계시록"]),
]

_LOOKUP = {}
for _full, _abbrs in BOOKS:
    _LOOKUP[_full] = _full
    for _a in _abbrs:
        _LOOKUP[_a] = _full
# '시편'처럼 이름 자체가 짧은 경우를 위해 긴 이름부터 맞춘다.
_NAMES_RE = "|".join(sorted(map(re.escape, _LOOKUP), key=len, reverse=True))

# 번역본 부기(예: ", 개역개정", ", 새번역")
_TRANS_NOTES = r"(?:개역개정|개역한글|새번역|표준새번역|쉬운성경|우리말성경|공동번역|현대인의\s*성경|NIV|ESV|KJV|NLT|NASB)"
_TRANS_OPT_RE = rf"(?:\s*,\s*{_TRANS_NOTES})?"

# 절 범위 토큰: "1", "23a", "1-6", "15-22, 28-30", "1절, 27-28절"
_VRANGE_ITEM = r"\d+[ab]?(?:\s*[-~]\s*\d+[ab]?)?\s*(?:절|편)?"
_VRANGE_LIST = rf"{_VRANGE_ITEM}(?:\s*,\s*{_VRANGE_ITEM})*"


def book_name(s: str) -> str | None:
    return _LOOKUP.get(s.strip())


def verse_num_int(v) -> int | None:
    """절 번호(14, '23a' 등)에서 정수 절 번호만 뽑는다."""
    if v is None:
        return None
    if isinstance(v, int):
        return v
    m = re.match(r"^(\d+)", str(v).strip())
    return int(m.group(1)) if m else None


def _parse_vnum(token: str) -> int | str:
    t = token.strip()
    return int(t) if t.isdigit() else t


# "사무엘상 3:1-11", "삿 11:1-6, 29-35"
COLON_REF_RE = re.compile(
    rf"(?P<book>{_NAMES_RE})\s*(?P<ch>\d+)\s*:\s*(?P<verses>\d+[ab]?(?:\s*[-~]\s*\d+[ab]?)?(?:\s*,\s*\d+[ab]?(?:\s*[-~]\s*\d+[ab]?)?)*)"
)

# "삼상 3장 1-11절", "삿 16장 15-22절, 28-30절", "막 10장"
KOR_REF_RE = re.compile(
    rf"(?P<book>{_NAMES_RE})\s*(?P<ch>\d+)\s*(?:장|편)(?:\s*(?P<verses>{_VRANGE_LIST}))?"
)

# 괄호 안 성경구절인지 판별 (진행 표시 '(반주)'와 구분할 때 사용)
PAREN_BIBLE_RE = re.compile(
    rf"^\(\s*(?:{_NAMES_RE})\s*\d+\s*(?::|(?:장|편))[^()]*\)$"
)

# 원고의 구절 시작 표기:
# 1) 장/절 형식: "(1절)", "(2-3절)", "(사사기 9장 23a절)", "(18장 1절, 27-28절)", "(요한복음 1장 1절, 14절)"
_HEAD_KOR_RE = re.compile(
    rf"^\(\s*(?:(?P<book>{_NAMES_RE})\s*)?(?:(?P<ch>\d+)\s*(?:장|편)\s*)?"
    rf"(?P<verses>\d+[ab]?(?:\s*[-~]\s*\d+[ab]?)?\s*절(?:\s*,\s*\d+[ab]?(?:\s*[-~]\s*\d+[ab]?)?\s*절?)*)"
    rf"{_TRANS_OPT_RE}\s*\)\s*(?:-\s*)?"
)
# 2) 콜론 형식: "(롬 3:24)", "(삿 11:1-6)", "(시 116:12-14, 개역개정)", "(요일 4:19절, 개역개정)"
_HEAD_COLON_RE = re.compile(
    rf"^\(\s*(?:(?P<book>{_NAMES_RE})\s*)?(?P<ch>\d+)\s*:\s*"
    rf"(?P<verses>{_VRANGE_LIST})"
    rf"{_TRANS_OPT_RE}\s*\)\s*(?:-\s*)?"
)

# 본문 중간에 다시 나오는 같은 장 구절 머리: "... 앞 절 문장. (5장 8절) - 다음 절 ...", "(사사기 9장 56절) - ..."
_INLINE_HEAD_RE = re.compile(
    rf"(?<=\s)\(\s*(?:(?P<book>{_NAMES_RE})\s*)?(?:(?P<ch>\d+)\s*(?:장|편|:)\s*)?"
    rf"(?P<verses>\d+[ab]?(?:\s*[-~]\s*\d+[ab]?)?)\s*절?{_TRANS_OPT_RE}\s*\)\s*-\s*"
)

# 본문 안에서 각 절의 시작: "14절 - ", "23a절 - "
VERSE_SPLIT_RE = re.compile(r"(?:(?<=\s)|^)(\d+[ab]?)\s*절\s*-\s*")


def is_parenthetical_citation(text: str) -> bool:
    """'(롬 3:24)', '(삿 17:6)', '(사사기 14장 6절)', '(막 10장)'처럼 성경 출처 괄호인지."""
    return bool(PAREN_BIBLE_RE.match(text.strip()))


def _clean_spec(raw_verses: str) -> str:
    s = re.sub(r"[절편]", "", raw_verses)
    s = re.sub(r"\s+", "", s).replace("~", "-")
    return s.strip(",")


def parse_main_passage(text: str):
    """원고 제목 등에서 오늘 본문을 찾는다.

    '사무엘상 3:1-11', '삿 11:1-6, 29-35', '삿 16장 15-22절, 28-30절' → ('사사기', 16, '사사기 16:15-22, 28-30')
    """
    for rx in (COLON_REF_RE, KOR_REF_RE):
        m = rx.search(text)
        if m:
            book, ch = _LOOKUP[m["book"]], int(m["ch"])
            ref = f"{book} {ch}"
            if m.groupdict().get("verses"):
                spec = _clean_spec(m["verses"])
                if spec:
                    ref += f":{_compact(spec)}"
            return book, ch, ref
    return None, None, None


def _split_single_segment(body: str, spec: str) -> list[dict]:
    """한 구절 덩어리 본문을 [{num, text}, ...]로 나눈다."""
    nums = _expand(spec)
    parts = list(VERSE_SPLIT_RE.finditer(body))
    verses = []
    if parts:
        lead = body[:parts[0].start()].strip()
        for i, p in enumerate(parts):
            end = parts[i + 1].start() if i + 1 < len(parts) else len(body)
            verses.append({"num": _parse_vnum(p.group(1)), "text": body[p.end():end].strip()})
        if lead:
            # "(신명기 17장 16-17절) 첫 절 ... 17절 - 둘째 절 ..."처럼 첫 절에만 '16절 -'을 생략한 경우
            first_explicit = verse_num_int(verses[0]["num"])
            first_expected = verse_num_int(nums[0]) if nums else None
            if first_expected is not None and first_explicit is not None and first_expected < first_explicit:
                verses.insert(0, {"num": nums[0], "text": lead})
            else:
                verses[0]["text"] = (lead + " " + verses[0]["text"]).strip()
    else:
        verses.append({"num": nums[0] if nums else None, "text": body})
    return verses


def parse_verse_block(text: str, default_book: str | None, default_ch: int | None):
    """밑줄 친 구절 덩어리를 {reference, book, chapter, verse_spec, verses:[{num, text}]}로 바꾼다.

    해석하지 못하면 None.
    """
    m = _HEAD_KOR_RE.match(text) or _HEAD_COLON_RE.match(text)
    if not m:
        return None
    book = _LOOKUP.get(m["book"]) if m["book"] else default_book
    ch = int(m["ch"]) if m["ch"] else default_ch
    if not book or not ch:
        return None
    first_spec = _clean_spec(m["verses"])
    rest = text[m.end():].strip()
    if not rest:
        return None

    # 본문 안에 "(5장 8절) - ...", "(사사기 9장 56절) - ..."처럼 같은 책·장의 구절이 이어지는지 확인
    segments = [(first_spec, rest)]
    inline_matches = []
    for im in _INLINE_HEAD_RE.finditer(rest):
        ibook = _LOOKUP.get(im["book"]) if im["book"] else book
        ich = int(im["ch"]) if im["ch"] else ch
        if ibook == book and ich == ch:
            inline_matches.append(im)

    if inline_matches:
        segments = []
        first_body = rest[:inline_matches[0].start()].strip()
        if first_body:
            segments.append((first_spec, first_body))
        for i, im in enumerate(inline_matches):
            end = inline_matches[i + 1].start() if i + 1 < len(inline_matches) else len(rest)
            seg_body = rest[im.end():end].strip()
            seg_spec = _clean_spec(im["verses"])
            if seg_body:
                segments.append((seg_spec, seg_body))

    verses = []
    specs = []
    for sp, seg_body in segments:
        specs.append(sp)
        verses.extend(_split_single_segment(seg_body, sp))

    verse_spec = _merge_specs(specs)
    reference = f"{book} {ch}:{_compact(verse_spec)}"
    return {"reference": reference, "book": book, "chapter": ch, "verse_spec": verse_spec, "verses": verses}


def merge_verse_blocks(first: dict, second: dict) -> dict:
    """같은 책·장의 연속된 구절 항목 두 개를 하나로 합친다 (예: 사사기 9:23a + 56 + 57a)."""
    spec = _merge_specs([first["verse_spec"], second["verse_spec"]])
    verses = list(first["verses"]) + list(second["verses"])
    ref = f"{first['book']} {first['chapter']}:{_compact(spec)}"
    return {
        "reference": ref,
        "book": first["book"],
        "chapter": first["chapter"],
        "verse_spec": spec,
        "verses": verses,
    }


def _merge_specs(specs: list[str]) -> str:
    parts = [p for sp in specs for p in sp.split(",") if p]
    return ",".join(parts)


def _expand(spec: str) -> list[int | str]:
    out: list[int | str] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            ai, bi = verse_num_int(a), verse_num_int(b)
            if ai is not None and bi is not None and a.isdigit() and b.isdigit():
                out += list(range(ai, bi + 1))
            else:
                out.append(_parse_vnum(a))
        else:
            out.append(_parse_vnum(part))
    return out


def _compact(spec: str) -> str:
    """'1,14' → '1, 14', '22-23' → '22-23'."""
    return ", ".join(p for p in spec.split(",") if p)


# ---------------------------------------------------------------- 성인예배 원고: 줄 첫머리 절 번호

# 줄 첫머리의 구절 머리: "[롬5:1-2, 우리말성경]", "[애3:22-23]", "(시 23:1)", "[요한복음 3장 16절]"
CITE_HEAD_RE = re.compile(
    rf"^[\[(]\s*(?P<book>{_NAMES_RE})\s*(?P<ch>\d+)\s*(?::|장|편)\s*(?P<verses>{_VRANGE_LIST})"
    rf"(?:\s*,\s*[^\[\]()]{{1,20}}?)?\s*[\])]\s*"
)
# 줄 첫머리의 절 번호: "3 가나다 …", "19a 라마바 …" ('1.'·'1)' 같은 목록 번호는 아님)
VERSE_LINE_RE = re.compile(r"^(\d{1,3}[ab]?)\s+(?=[^\s\d])")
_ELLIPSIS_END_RE = re.compile(r"\s*(?:\.{3,}|…+)\s*$")


def cite_head(line: str):
    """줄이 '[롬5:1-2, 우리말성경]' 같은 구절 머리로 시작하면 match, 아니면 None."""
    return CITE_HEAD_RE.match(line.strip())


def verse_line_number(line: str, max_num: int = 176) -> int | None:
    """줄이 '3 가나다 …'처럼 절 번호로 시작하면 그 번호(정수), 아니면 None."""
    m = VERSE_LINE_RE.match(line.strip())
    if not m:
        return None
    n = verse_num_int(m.group(1))
    return n if n is not None and 1 <= n <= max_num else None


def passage_verse_numbers(ref: str | None) -> set[int]:
    """'요한복음 1:1-12' → {1, …, 12}. 해석하지 못하면 빈 집합."""
    if not ref or ":" not in ref:
        return set()
    out = set()
    for n in _expand(_clean_spec(ref.split(":", 1)[1])):
        i = verse_num_int(n)
        if i is not None:
            out.add(i)
    return out


def _spec_from_nums(nums: list) -> str:
    """[5, 6] → '5-6', [18, '19a'] → '18-19a', [1, 14] → '1,14'."""
    def is_partial(n):
        return isinstance(n, str) and not n.isdigit()

    parts, start, prev = [], None, None
    for n in nums:
        i = verse_num_int(n)
        if start is not None and not is_partial(prev) and i is not None and i == verse_num_int(prev) + 1:
            prev = n
            continue
        if start is not None:
            parts.append(str(start) if start == prev else f"{start}-{prev}")
        start = prev = n
    if start is not None:
        parts.append(str(start) if start == prev else f"{start}-{prev}")
    return ",".join(parts)


def parse_numbered_verses(lines: list[str], default_book: str | None, default_ch: int | None,
                          max_num: int = 176):
    """성인예배 원고의 구절 덩어리(강제 줄바꿈 단위 줄 목록)를 parse_verse_block과 같은 dict로 바꾼다.

    - 첫 줄이 '[롬5:1-2, 우리말성경]' 같은 머리로 시작하면 책·장·절을 거기서 읽는다. 없으면 오늘 본문의 책·장.
    - '1 가나다 …'처럼 줄 첫머리 숫자가 절 번호다. 번호 없이 이어지는 줄은 앞 절에 붙인다.
    - 머리 뒤에 번호 없이 바로 본문이 오면(예: '[롬 12:2] 너희는 …') 머리의 절 번호를 쓴다.
    - 마지막 절이 '...'로 끝나면 절 일부만 인용한 것으로 보고 번호에 'a'를 붙인다(19 → 19a).
    해석하지 못하면 None.
    """
    lines = [ln.strip() for ln in lines if ln and ln.strip()]
    if not lines:
        return None
    book, ch, spec_nums, cite_spec = default_book, default_ch, [], None
    m = cite_head(lines[0])
    if m:
        book, ch = _LOOKUP.get(m["book"]), int(m["ch"])
        cite_spec = _clean_spec(m["verses"])
        spec_nums = _expand(cite_spec)
        rest = lines[0][m.end():].strip()
        lines = ([rest] if rest else []) + lines[1:]
    if not book or not ch:
        return None

    verses, lead = [], []
    for ln in lines:
        vm = VERSE_LINE_RE.match(ln)
        n = verse_num_int(vm.group(1)) if vm else None
        prev_n = verse_num_int(verses[-1]["num"]) if verses else None
        if vm and n is not None and 1 <= n <= max_num and (prev_n is None or n > prev_n):
            verses.append({"num": _parse_vnum(vm.group(1)), "text": ln[vm.end():].strip()})
        elif verses:
            verses[-1]["text"] = (verses[-1]["text"] + " " + ln).strip()
        else:
            lead.append(ln)
    lead_text = " ".join(lead).strip()
    if lead_text:
        if verses:
            first = verse_num_int(verses[0]["num"])
            if spec_nums and verse_num_int(spec_nums[0]) is not None and verse_num_int(spec_nums[0]) < first:
                verses.insert(0, {"num": spec_nums[0], "text": lead_text})
            else:
                verses[0]["text"] = (lead_text + " " + verses[0]["text"]).strip()
        elif cite_spec:
            verses = [{"num": spec_nums[0] if len(spec_nums) == 1 else None, "text": lead_text}]
        else:
            return None
    if not verses:
        return None

    last = verses[-1]
    if _ELLIPSIS_END_RE.search(last["text"]):
        last["text"] = _ELLIPSIS_END_RE.sub("", last["text"])
        if isinstance(last["num"], int):
            last["num"] = f"{last['num']}a"
    nums = [v["num"] for v in verses if v["num"] is not None]
    spec = _spec_from_nums(nums) if nums else (cite_spec or "")
    if not spec:
        return None
    return {"reference": f"{book} {ch}:{_compact(spec)}", "book": book, "chapter": ch, "verse_spec": spec,
            "verses": verses, "cited": bool(cite_spec)}
