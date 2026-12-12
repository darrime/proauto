"""A단계: 설교 원고 PDF에서 표시(밑줄, 글자색, 형광펜)를 읽어 '표시 구간' 목록을 만든다.

원고 형식: Pages, 한글(HWP → PDF 저장), Word 등에서 내보낸 PDF.
- 밑줄: PDF 안에서 글자 아래 가로선(선 또는 아주 얇은 사각형)으로 그려진다.
- 글자색: 글자마다 색 정보가 있다.
- 형광펜: 글자 뒤에 칠해진 사각형.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import pymupdf


@dataclass
class Char:
    c: str
    page: int            # 1부터
    underline: bool
    color: str           # black / red / blue / other
    bold: bool
    highlight: bool
    line: int = 0        # 그 쪽 안에서 몇 번째 줄인지(대략, 1부터)


@dataclass
class Mark:
    """원고에서 하나로 이어진 표시 구간."""
    kind: str            # underline / color / highlight
    page: int
    chars: list = field(default_factory=list)   # list[Char]
    order: int = 0       # 원고 안에서의 순서

    @property
    def text(self) -> str:
        return normalize("".join(ch.c for ch in self.chars))

    @property
    def line(self) -> int:
        return self.chars[0].line if self.chars else 0

    @property
    def main_color(self) -> str:
        cols = [ch.color for ch in self.chars if not ch.c.isspace()]
        return max(set(cols), key=cols.count) if cols else "black"


def normalize(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def classify_color(rgb_int: int, cfg: dict) -> str:
    r, g, b = (rgb_int >> 16) & 255, (rgb_int >> 8) & 255, rgb_int & 255
    if r > 150 and g < 110 and b < 110:
        return "red"
    if b > 120 and r < 90 and b > g:
        return "blue"
    if max(r, g, b) < 80:
        return "black"
    return "other"


def _page_shapes(page):
    """밑줄 선과 형광펜 사각형을 모은다."""
    ulines, highlights = [], []
    for dr in page.get_drawings():
        r = dr["rect"]
        if r.width < 3:
            continue
        if r.height < 1.6:                       # 가로선 또는 얇은 사각형 = 밑줄
            ulines.append(r)
        elif dr["type"] == "f" and dr.get("fill") and r.height < 30:
            fill = dr["fill"]
            if fill and min(fill) < 0.95 and not (fill[0] > 0.97 and fill[1] > 0.97 and fill[2] > 0.97):
                highlights.append(r)
    return ulines, highlights


def read_chars(pdf_path: str, cfg: dict) -> list[list[Char]]:
    """문단(블록) 단위로 글자 목록을 돌려준다. 줄바꿈은 글자로 넣지 않는다.

    PDF는 원래 띄어쓰기를 줄 끝의 공백 글자로 보존하므로, 줄을 이어붙일 때 공백을 따로 넣지 않는다.
    """
    doc = pymupdf.open(pdf_path)
    paragraphs: list[list[Char]] = []
    for pno, page in enumerate(doc, start=1):
        ulines, highlights = _page_shapes(page)
        raw = page.get_text("rawdict")
        line_no = 0
        for block in raw["blocks"]:
            para: list[Char] = []
            for line in block.get("lines", []):
                line_no += 1
                for span in line["spans"]:
                    col = classify_color(span["color"], cfg)
                    bold = "bold" in span["font"].lower() or bool(span["flags"] & 16)
                    for ch in span["chars"]:
                        x0, y0, x1, y1 = ch["bbox"]
                        cx, cy, h = (x0 + x1) / 2, (y0 + y1) / 2, (y1 - y0)
                        ul = any(u.x0 - 1 <= cx <= u.x1 + 1 and y0 + h * 0.6 <= u.y0 <= y1 + 4 for u in ulines)
                        hl = any(r.x0 - 1 <= cx <= r.x1 + 1 and r.y0 - 2 <= cy <= r.y1 + 2 for r in highlights)
                        para.append(Char(ch["c"], pno, ul, col, bold, hl, line_no))
            if para:
                paragraphs.append(para)
    return paragraphs


def _runs(paragraphs, pred, kind):
    """pred가 참인 글자가 이어지는 구간을 모은다.

    - 구간 안의 공백은 이어준다.
    - 문단이 바뀌면 끊는다. 단, 페이지가 넘어가며 문단이 이어지는 경우(앞 문단 끝과 다음 문단 시작이 모두 표시됨)는 잇는다.
    """
    marks, cur = [], None
    prev_para_last = None
    for para in paragraphs:
        first_real = next((c for c in para if not c.c.isspace()), None)
        continues = (
            cur is not None and prev_para_last is not None and first_real is not None
            and first_real.page != prev_para_last.page and pred(prev_para_last) and pred(first_real)
        )
        if cur is not None and not continues:
            marks.append(cur)
            cur = None
        for ch in para:
            if pred(ch):
                if cur is None:
                    cur = Mark(kind, ch.page)
                cur.chars.append(ch)
            elif ch.c.isspace() and cur is not None:
                cur.chars.append(ch)
            else:
                if cur is not None:
                    marks.append(cur)
                    cur = None
        prev_para_last = next((c for c in reversed(para) if not c.c.isspace()), None)
    if cur is not None:
        marks.append(cur)
    return [m for m in marks if m.text]


def extract_marks(pdf_path: str, cfg: dict) -> tuple[list[Mark], str]:
    """표시 구간 목록과 원고 전체 텍스트를 돌려준다."""
    paragraphs = read_chars(pdf_path, cfg)
    full_chars = [c for p in paragraphs for c in p]
    index_of = {id(c): i for i, c in enumerate(full_chars)}

    marks = []
    marks += _runs(paragraphs, lambda c: c.underline, "underline")
    marks += _runs(paragraphs, lambda c: c.color in ("red", "blue") and not c.underline, "color")
    marks += _runs(paragraphs, lambda c: c.highlight, "highlight")
    for m in marks:
        m.order = index_of[id(m.chars[0])]
    marks.sort(key=lambda m: (m.order, m.kind))
    full_text = "\n".join(normalize("".join(c.c for c in p)) for p in paragraphs)
    return marks, full_text
