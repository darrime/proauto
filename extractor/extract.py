"""A단계: 설교 원고 PDF에서 표시(밑줄, 글자색, 형광펜)를 읽어 '표시 구간' 목록을 만든다.

원고 형식: Pages, 한글(HWP → PDF 저장), Word 등에서 내보낸 PDF.
- 밑줄: PDF 안에서 글자 아래 가로선(선 또는 아주 얇은 사각형)으로 그려진다.
- 글자색: 글자마다 색 정보가 있다.
- 형광펜: 글자 뒤에 칠해진 사각형.
"""
from __future__ import annotations

import re
import statistics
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
    para_id: int = 0     # 원고 문단 번호 (빈 줄 간격 없이 이어진 구간 판별용)

    @property
    def text(self) -> str:
        return normalize("".join(ch.c for ch in self.chars))

    @property
    def line(self) -> int:
        return self.chars[0].line if self.chars else 0

    @property
    def raw_text(self) -> str:
        """강제 줄바꿈(\\n)을 보존한 텍스트 (통자막 다중 줄 조판용)."""
        lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in "".join(ch.c for ch in self.chars).split("\n")]
        return "\n".join(ln for ln in lines if ln)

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


_LOW_PUNCT = set(".,_-·…ㆍ")


def _is_invisible_glyph(c: str, bbox, gray_pix: bytes, pw: int, ph: int) -> bool:
    """일부 글꼴(macOS Quartz + 나눔고딕 등)에서 개행 제어문자가 '$'나 '!'로 매핑되어
    투명(잉크 없음)하게 들어가는 경우를 걸러낸다."""
    if c.isspace() or c in _LOW_PUNCT:
        return False
    x0, y0, x1, y1 = bbox
    h = y1 - y0
    if h <= 0 or x1 <= x0:
        return False
    # 밑줄과 겹치지 않는 상단 70% 영역에 글자 획 명암 대비가 전혀 없으면 투명 제어문자다.
    ix0 = max(0, int(x0))
    iy0 = max(0, int(y0))
    ix1 = min(pw, int(x1) + 1)
    iy1 = min(ph, int(y0 + h * 0.70) + 1)
    if ix1 <= ix0 or iy1 <= iy0:
        return False
    lo, hi = 255, 0
    for y in range(iy0, iy1):
        row_off = y * pw
        for x in range(ix0, ix1):
            v = gray_pix[row_off + x]
            if v < lo:
                lo = v
            if v > hi:
                hi = v
            if hi - lo >= 15:
                return False
    return True


@dataclass
class _LineInfo:
    page: int
    line_no: int
    x0: float
    y0: float
    x1: float
    y1: float
    chars: list[Char]
    hard_end: bool = False  # 투명 개행 기호 등으로 문단 끝이 명시된 줄


def _read_page_lines(doc, cfg: dict) -> list[list[_LineInfo]]:
    """쪽마다 줄(_LineInfo) 목록을 읽는다."""
    pages_out: list[list[_LineInfo]] = []
    for pno, page in enumerate(doc, start=1):
        ulines, highlights = _page_shapes(page)
        pix = page.get_pixmap(dpi=72, colorspace=pymupdf.csGRAY, annots=False)
        pw, ph, gbytes = pix.width, pix.height, pix.samples
        raw = page.get_text("rawdict")
        line_no = 0
        plines: list[_LineInfo] = []
        for block in raw["blocks"]:
            for line in block.get("lines", []):
                line_no += 1
                lchars: list[Char] = []
                hard_end = False
                for span in line["spans"]:
                    col = classify_color(span["color"], cfg)
                    bold = "bold" in span["font"].lower() or bool(span["flags"] & 16)
                    for ch in span["chars"]:
                        c = ch["c"]
                        x0, y0, x1, y1 = ch["bbox"]
                        if _is_invisible_glyph(c, ch["bbox"], gbytes, pw, ph):
                            hard_end = True
                            continue
                        cx, cy, h = (x0 + x1) / 2, (y0 + y1) / 2, (y1 - y0)
                        ul = any(u.x0 - 1 <= cx <= u.x1 + 1 and y0 + h * 0.6 <= u.y0 <= y1 + 4 for u in ulines)
                        hl = any(r.x0 - 1 <= cx <= r.x1 + 1 and r.y0 - 2 <= cy <= r.y1 + 2 for r in highlights)
                        lchars.append(Char(c, pno, ul, col, bold, hl, line_no))
                if lchars and any(not c.c.isspace() for c in lchars):
                    lx0, ly0, lx1, ly1 = line["bbox"]
                    plines.append(_LineInfo(pno, line_no, lx0, ly0, lx1, ly1, lchars, hard_end))
        pages_out.append(plines)
    return pages_out


def _next_word_wont_fit(prev_ln: _LineInfo, cur_ln: _LineInfo, right_margin: float) -> bool:
    """어절 단위로 줄을 바꾸는 왼쪽 정렬 원고: 다음 줄 첫 어절이 앞 줄 남은 자리에 들어가지 않아서
    일찍 넘어간 줄이면 자동 줄바꿈(soft wrap)으로 본다. 어절 폭은 다음 줄의 평균 글자 폭으로 어림한다."""
    n = len(cur_ln.chars)
    if n == 0 or cur_ln.x1 <= cur_ln.x0:
        return False
    avg_w = (cur_ln.x1 - cur_ln.x0) / n
    word = 0
    for ch in cur_ln.chars:
        if ch.c.isspace():
            if word:
                break
            continue
        word += 1
    return prev_ln.x1 + avg_w * (word + 0.5) > right_margin


def read_chars(pdf_path: str, cfg: dict) -> list[list[Char]]:
    """문단 단위로 글자 목록을 돌려준다.

    PyMuPDF의 block 분할은 줄 간격이 넓으면 한 문단을 줄마다 쪼개고,
    줄 간격이 좁으면 엔터로 나눈 별개 항목도 한 block으로 묶는다.
    따라서 실제 줄 간격(dy)과 오른쪽 여백 도달 여부로 자동 줄바꿈(soft wrap)과
    강제 줄바꿈(hard break)을 직접 판별한다.
    - 문단 사이 빈 간격(dy > 기본 줄간격 * 1.35)이 있으면 새 문단으로 나눈다.
    - 빈 간격 없이 강제 줄바꿈만 된 경우, 같은 문단 안에 '\\n' 글자(비표시 경계)를 넣어
      파란 통자막은 여러 줄을 한 슬라이드로 유지하고, 일반 밑줄 항목은 줄마다 나뉘게 한다.
    """
    with pymupdf.open(pdf_path) as doc:
        pages_lines = _read_page_lines(doc, cfg)

    paragraphs: list[list[Char]] = []
    for plines in pages_lines:
        if not plines:
            continue
        wide_x1 = sorted(ln.x1 for ln in plines if (ln.x1 - ln.x0) > 180)
        right_margin = wide_x1[int(len(wide_x1) * 0.85)] if wide_x1 else max(ln.x1 for ln in plines)
        dys = [plines[i + 1].y0 - plines[i].y0 for i in range(len(plines) - 1)
               if 8.0 <= (plines[i + 1].y0 - plines[i].y0) <= 28.0]
        line_step = statistics.median(dys) if dys else 15.0

        cur_para: list[Char] = list(plines[0].chars)
        for i in range(1, len(plines)):
            prev_ln, cur_ln = plines[i - 1], plines[i]
            dy = cur_ln.y0 - prev_ln.y0
            para_gap = dy < -2.0 or dy > line_step * 1.35 or abs(cur_ln.x0 - prev_ln.x0) > 25.0
            if para_gap:
                paragraphs.append(cur_para)
                cur_para = list(cur_ln.chars)
                continue

            # 같은 문단 간격 안에서의 줄바꿈: 오른쪽 여백 근처까지 채웠고 강제 개행 기호가 없으면 soft wrap
            soft_wrap = (not prev_ln.hard_end) and (
                prev_ln.x1 >= right_margin - 38.0 or _next_word_wont_fit(prev_ln, cur_ln, right_margin))
            if not soft_wrap:
                # 강제 개행(\n): 앞뒤 줄의 공통 속성 유무에 따라 처리할 수 있도록 개행 표시자를 넣는다.
                last_ch = prev_ln.chars[-1]
                cur_para.append(Char("\n", prev_ln.page, False, "black", False, False, prev_ln.line_no))
            cur_para.extend(cur_ln.chars)
        if cur_para:
            paragraphs.append(cur_para)
    return paragraphs


def _is_blue_dominant(chars: list[Char]) -> bool:
    cols = [c.color for c in chars if not c.c.isspace()]
    return bool(cols) and cols.count("blue") * 2 >= len(cols)


def _runs(paragraphs, pred, kind, join_hard_breaks_for_blue=False, join_hard_breaks=False):
    """pred가 참인 글자가 이어지는 구간을 모은다.

    - 같은 줄 안의 공백(' ', '\\t')은 이어준다.
    - 강제 개행('\\n')에서는 기본적으로 끊되, 파란 통자막처럼 여러 줄이 한 슬라이드인 경우는 잇는다.
      join_hard_breaks=True면 다음 줄도 표시되어 있을 때 항상 잇는다(성인예배: 여러 줄 빨간 성경구절).
    - 쪽이 넘어가며 문단이 이어지는 경우(앞 쪽 끝과 다음 쪽 시작이 모두 표시됨)는 잇는다.
    """
    marks, cur = [], None
    prev_para_last = None
    for pid, para in enumerate(paragraphs):
        first_real = next((c for c in para if not c.c.isspace()), None)
        continues = (
            cur is not None and prev_para_last is not None and first_real is not None
            and first_real.page != prev_para_last.page and pred(prev_para_last) and pred(first_real)
        )
        if cur is not None and not continues:
            marks.append(cur)
            cur = None

        for idx, ch in enumerate(para):
            if ch.c == "\n":
                if cur is not None:
                    nxt_real = next((c for c in para[idx + 1:] if not c.c.isspace()), None)
                    keep_joining = nxt_real is not None and pred(nxt_real) and (
                        join_hard_breaks
                        or (join_hard_breaks_for_blue
                            and (_is_blue_dominant(cur.chars) or nxt_real.color == "blue"))
                    )
                    if keep_joining:
                        cur.chars.append(ch)
                    else:
                        marks.append(cur)
                        cur = None
                continue
            if pred(ch):
                if cur is None:
                    cur = Mark(kind, ch.page, para_id=pid)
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
    if cfg.get("rules", {}).get("mode") == "adult":
        # 성인예배: 빨간 글씨(밑줄 포함)가 자막. 검은 밑줄은 설교자 표시일 뿐 자막이 아니다.
        marks += _runs(paragraphs, lambda c: c.color == "red" and not c.highlight, "color", join_hard_breaks=True)
        marks += _runs(paragraphs, lambda c: c.color == "blue" and not c.highlight, "color",
                       join_hard_breaks_for_blue=True)
    else:
        # 형광펜과 밑줄이 동시에 칠해진 대지 제목이 두 번 나오지 않도록 형광펜 글자는 밑줄/색 추출에서 제외
        marks += _runs(paragraphs, lambda c: c.underline and not c.highlight, "underline",
                       join_hard_breaks_for_blue=True)
        marks += _runs(paragraphs, lambda c: c.color in ("red", "blue") and not c.underline and not c.highlight,
                       "color", join_hard_breaks_for_blue=True)
    marks += _runs(paragraphs, lambda c: c.highlight, "highlight", join_hard_breaks_for_blue=False)
    for m in marks:
        real_first = next((c for c in m.chars if c.c != "\n" and id(c) in index_of), m.chars[0])
        m.order = index_of.get(id(real_first), 0)
    marks.sort(key=lambda m: (m.order, m.kind))
    full_text = "\n".join(normalize("".join(c.c for c in p)) for p in paragraphs)
    return marks, full_text
