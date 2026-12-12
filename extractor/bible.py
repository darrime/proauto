"""성경 책 이름과 약어, 그리고 '(요한복음 1장 1절, 14절) 1절 - ... 14절 - ...' 같은 구절 표기 해석."""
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


def book_name(s: str) -> str | None:
    return _LOOKUP.get(s.strip())


# "사무엘상 3:1-11", "삼상 3:7"
COLON_REF_RE = re.compile(rf"(?P<book>{_NAMES_RE})\s*(?P<ch>\d+)\s*:\s*(?P<v1>\d+)(?:\s*-\s*(?P<v2>\d+))?")

# 원고의 구절 시작 표기: "(1절)", "(2-3절)", "(아모스 8장 11절)", "(요한복음 1장 1절, 14절)", "(사무엘상 3장 19-21절)"
VERSE_HEAD_RE = re.compile(
    rf"^\(\s*(?:(?P<book>{_NAMES_RE})\s*)?(?:(?P<ch>\d+)\s*장\s*)?(?P<verses>\d+(?:\s*[-~,]\s*\d+)*)\s*절(?P<more>(?:\s*,\s*\d+(?:\s*-\s*\d+)?\s*절)*)\s*\)\s*-?\s*"
)
# 본문 안에서 각 절의 시작: "14절 - "
VERSE_SPLIT_RE = re.compile(r"(?:(?<=\s)|^)(\d+)\s*절\s*-\s*")


KOR_REF_RE = re.compile(rf"(?P<book>{_NAMES_RE})\s*(?P<ch>\d+)\s*장(?:\s*(?P<v1>\d+)(?:\s*[-~]\s*(?P<v2>\d+))?\s*절)?")


def parse_main_passage(text: str):
    """원고 제목 등에서 오늘 본문을 찾는다.

    '사무엘상 3:1-11', '삼상 3장 1-11절' → ('사무엘상', 3, '사무엘상 3:1-11')
    """
    for rx in (COLON_REF_RE, KOR_REF_RE):
        m = rx.search(text)
        if m:
            book, ch = _LOOKUP[m["book"]], int(m["ch"])
            ref = f"{book} {ch}"
            if m["v1"]:
                ref += f":{m['v1']}" + (f"-{m['v2']}" if m["v2"] else "")
            return book, ch, ref
    return None, None, None


def parse_verse_block(text: str, default_book: str | None, default_ch: int | None):
    """밑줄 친 구절 덩어리를 {reference, book, chapter, verses:[{num, text}]}로 바꾼다.

    해석하지 못하면 None.
    """
    m = VERSE_HEAD_RE.match(text)
    if not m:
        return None
    book = _LOOKUP.get(m["book"]) if m["book"] else default_book
    ch = int(m["ch"]) if m["ch"] else default_ch
    if not book or not ch:
        return None
    verse_spec = (m["verses"] + (m["more"] or "")).replace("절", "")
    verse_spec = re.sub(r"\s+", "", verse_spec).replace("~", "-")
    body = text[m.end():].strip()

    nums = _expand(verse_spec)
    parts = list(VERSE_SPLIT_RE.finditer(body))
    verses = []
    if parts:
        lead = body[:parts[0].start()].strip()
        for i, p in enumerate(parts):
            end = parts[i + 1].start() if i + 1 < len(parts) else len(body)
            verses.append({"num": int(p.group(1)), "text": body[p.end():end].strip()})
        if lead:  # "N절 -" 앞에 붙은 글이 있으면 첫 절에 붙인다
            verses[0]["text"] = (lead + " " + verses[0]["text"]).strip()
    else:
        verses.append({"num": nums[0] if nums else None, "text": body})

    reference = f"{book} {ch}:{_compact(verse_spec)}"
    return {"reference": reference, "book": book, "chapter": ch, "verse_spec": verse_spec, "verses": verses}


def _expand(spec: str) -> list[int]:
    out = []
    for part in spec.split(","):
        if "-" in part:
            a, b = part.split("-", 1)
            if a.isdigit() and b.isdigit():
                out += list(range(int(a), int(b) + 1))
        elif part.isdigit():
            out.append(int(part))
    return out


def _compact(spec: str) -> str:
    """'1,14' → '1, 14', '22-23' → '22-23'."""
    return ", ".join(spec.split(","))
