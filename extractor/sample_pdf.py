"""시험용 가짜 설교 원고 PDF를 만든다 (실제 원고 없이 테스트·시연하기 위해).

모든 문장은 지어낸 것이며 실제 설교나 성경 번역문이 아니다.
한글/Pages에서 PDF로 내보낸 원고처럼 만든다.
- 본문: 검은 글씨, 문단 안의 줄은 촘촘히, 문단 사이는 조금 띄움 (PyMuPDF가 문단을 한 블록으로 읽음)
- 줄 끝 띄어쓰기는 공백 글자로 남김 (실제 내보내기와 같음)
- 밑줄: 글자 아래 얇은 가로선. underline_style="rect"는 얇게 칠한 사각형, "line"은 선
  (내보내는 프로그램에 따라 둘 다 나온다)
- 글자색: 빨강, 파랑
- 형광펜: 글자 뒤에 먼저 칠한 노란 사각형

사용법:
    python sample_pdf.py 견본원고.pdf [--underline rect|line]
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass

import pymupdf

# ---------------------------------------------------------------- 색

BLACK = (0.0, 0.0, 0.0)
RED = (0.91, 0.11, 0.14)
BLUE = (0.05, 0.28, 0.86)
YELLOW = (1.0, 0.95, 0.2)

# ---------------------------------------------------------------- 원고 내용 (테스트가 기대값으로 같이 씀)

TITLE_LINE = "261213_주일예배_요한복음 1:1-5_샘플 설교 제목"
SERMON_TITLE = "샘플 설교 제목"
SECTION_1 = "#1. 첫 번째 대지"
SECTION_2 = "#2. 두 번째 대지"

# 밑줄 + "(1절) -": 책 이름이 없으므로 제목의 본문(요한복음 1장)으로 해석되어야 한다
VERSE_1_HEAD = "(1절) - "
VERSE_1_TEXT = "새벽의 빛이 언덕 위에 먼저 닿았고, 사람들은 그 빛을 보며 하루를 시작하였다."

# 밑줄 + 책 이름과 이어지지 않는 두 절
VERSE_PAIR_HEAD = "(요한복음 1장 1절, 4절) "
VERSE_PAIR_1 = "처음에 한 목소리가 있었고 그 목소리는 고요한 들판을 깨웠다."
VERSE_PAIR_4_BEFORE = "그 목소리 안에 "
VERSE_PAIR_4_EM = "살리는 힘"          # 밑줄 안의 빨간 글씨
VERSE_PAIR_4_AFTER = "이 있어 어두운 골짜기마다 등불이 켜졌다."
VERSE_PAIR_4 = VERSE_PAIR_4_BEFORE + VERSE_PAIR_4_EM + VERSE_PAIR_4_AFTER

# 밑줄 = 하단자막
LT_SHORT = "기다림도 믿음의 한 모습입니다."
LT_EMPH_BEFORE = "우리는 오늘도 "
LT_EMPH_EM = "작은 순종"            # 밑줄 안의 빨간 글씨 = 강조
LT_EMPH_AFTER = "을 선택하며 하루를 시작합니다."
LT_EMPH = LT_EMPH_BEFORE + LT_EMPH_EM + LT_EMPH_AFTER
LT_LONG = ("말씀은 멀리 있는 옛날이야기가 아니라 오늘 우리의 식탁과 일터에서 조용히 들려오는 목소리입니다. "
           "그 목소리에 귀를 기울일 때 평범한 하루가 감사의 하루로 바뀌어 갑니다.")          # 2장으로 나뉨
LT_TOO_LONG = ("우리는 때때로 너무 바빠서 곁에 있는 사람의 얼굴을 제대로 보지 못합니다. "
               "아침에는 일정에 쫓기고 저녁에는 피곤에 지쳐 하루를 마무리합니다. "
               "그러나 잠시 멈추어 서서 숨을 고르면 그동안 놓쳤던 작은 친절과 고마운 손길이 보이기 시작합니다. "
               "이번 한 주는 하루에 한 번씩 멈추어 서서 고마운 이름 하나를 떠올리고, "
               "그 사람에게 짧은 인사라도 건네 보시기 바랍니다.")     # 하단자막 2장에도 넘침 → 통자막

# 파란 글씨 = 추가 통자막, 짧은 파란 괄호 = 진행 표시
BLUE_TEXT = ("함께 생각해 볼 질문입니다. 나는 오늘 어떤 작은 빛을 보았습니까? "
             "그 빛을 누구와 나누고 싶습니까? 짧게 적어 보고 옆 사람과 이야기해 봅시다.")
CUE_NOTE = "(반주)"

# 빨간 이미지 자리 표시
IMAGE_SLOT = "그림1"
IMAGE_ON = "[그림1 ON]"
IMAGE_OFF = "[그림1 OFF]"

# 밑줄 없이 빨간 글씨만 = 하단자막 + 확인 필요
RED_ONLY = "오늘 받은 은혜를 내일로 미루지 맙시다."

# 표시 없는 본문: 자막이 되면 안 된다
BODY = [
    "이 원고는 자막 추출기를 시험하려고 지어낸 견본입니다. 표시가 없는 문단은 자막으로 만들어지지 않아야 합니다.",
    ("오늘은 아침 산책길에서 있었던 작은 이야기로 말씀을 시작하겠습니다. 길가의 나무들은 계절이 바뀌는 것을 조용히 알려 주었고, "
     "바람은 어제보다 조금 더 차가웠습니다. 저는 그 길을 천천히 걸으며 지난 한 해를 돌아보았습니다."),
    "그때 문득 이런 생각이 들었습니다.",
    "우리는 자주 서두르지만 계절은 서두르지 않습니다.",
    "첫 번째로 생각해 볼 것은 시작에 관한 이야기입니다. 모든 시작은 생각보다 작고 조용합니다.",
    ("이 구절은 큰 소리보다 작은 빛이 먼저 온다는 것을 보여 줍니다. 아무도 눈치채지 못하는 사이에 하루가 열리고, "
     "그 하루를 어떻게 맞이할지는 우리에게 맡겨져 있습니다."),
    "사진 속의 오래된 우물은 마을 사람들이 날마다 물을 길어 올리던 곳이었습니다.",
    ("우물가에는 늘 이야기가 있었고, 사람들은 그곳에서 서로의 안부를 물었습니다. "
     "물을 긷는 일은 고단했지만 그 길에서 이웃을 만나는 기쁨이 있었습니다."),
    "두 번째로 생각해 볼 것은 빛과 생명의 관계입니다. 빛이 닿는 곳에는 언제나 자라나는 것이 있습니다.",
    "골짜기에 켜진 등불은 길을 잃은 사람에게 방향을 알려 줍니다. 등불 하나는 작지만 여러 개가 모이면 마을 전체가 밝아집니다.",
    ("어느 작은 마을에 날마다 해 질 무렵 골목 끝의 등을 켜는 노인이 있었습니다. 아무도 그 일을 부탁하지 않았지만 "
     "노인은 비가 오는 날에도 바람이 부는 날에도 같은 시간에 사다리를 들고 나섰습니다."),
    ("사람들은 처음에 그 일을 대수롭지 않게 여겼습니다. 그런데 노인이 몸이 아파 며칠 나오지 못하자 "
     "골목은 금세 어두워졌고, 아이들은 집으로 가는 길을 무서워하기 시작했습니다."),
    ("그제야 사람들은 그 작은 불빛이 얼마나 많은 발걸음을 지켜 주었는지 알게 되었습니다. "
     "다음 날부터 이웃들은 돌아가며 등을 켜기로 하였고, 골목은 다시 환해졌습니다."),
    ("우리의 하루에도 이런 작은 등불이 있습니다. 누군가 먼저 건넨 인사, 말없이 치워 둔 자리, "
     "늦은 밤 보내 준 짧은 안부가 그렇습니다. 눈에 잘 띄지 않지만 그것이 공동체를 밝힙니다."),
    ("그렇다면 나는 어디에서 등을 켜는 사람이 될 수 있을까요. 거창한 일이 아니어도 괜찮습니다. "
     "내가 머무는 자리에서 할 수 있는 한 가지를 찾아보는 것으로 충분합니다."),
    ("가정에서는 식탁을 먼저 차리는 사람이 될 수 있고, 일터에서는 어려운 일을 조용히 나누어 드는 동료가 될 수 있습니다. "
     "교회에서는 처음 온 사람의 이름을 기억해 주는 친구가 될 수 있습니다. 그렇게 켜진 불빛은 생각보다 멀리 갑니다."),
    "이제 함께 기도하며 말씀을 마치겠습니다. 이 마지막 문단에도 표시가 없으므로 자막이 만들어지지 않아야 합니다.",
]


@dataclass(frozen=True)
class Style:
    color: tuple = BLACK
    underline: bool = False
    highlight: bool = False


PLAIN = Style()


def T(text):                       # 표시 없는 검은 글씨
    return (text, PLAIN)


def U(text, color=BLACK):          # 밑줄 (글자색 지정 가능)
    return (text, Style(color, underline=True))


def R(text):                       # 빨간 글씨 (밑줄 없음)
    return (text, Style(RED))


def B(text):                       # 파란 글씨
    return (text, Style(BLUE))


def H(text):                       # 노란 형광펜
    return (text, Style(highlight=True))


PAGE_BREAK = ("page-break", 0)


def LINES_LEFT(n):                 # 이 쪽에 n줄만 남도록 띄움 → 다음 문단이 쪽을 넘어가며 이어짐
    return ("lines-left", n)


def manuscript():
    """문단 목록. 문단 = [(글, Style), ...], PAGE_BREAK 또는 LINES_LEFT(n)."""
    return [
        [H(TITLE_LINE)],
        [T(BODY[0])],
        [T(BODY[1])],
        [T(BODY[2] + " "), U(LT_SHORT), T(" " + BODY[3])],     # 문단 중간의 밑줄 한 문장
        [B(CUE_NOTE)],
        [H(SECTION_1)],
        [T(BODY[4])],
        [U(VERSE_1_HEAD + VERSE_1_TEXT)],
        [T(BODY[5])],
        [U(LT_EMPH_BEFORE), U(LT_EMPH_EM, RED), U(LT_EMPH_AFTER)],
        [R(IMAGE_ON)],
        [T(BODY[6] + " "), R(IMAGE_OFF)],                       # 문단 끝에 붙은 [그림1 OFF]
        [T(BODY[7])],
        [U(LT_LONG)],
        [B(BLUE_TEXT)],
        PAGE_BREAK,
        [H(SECTION_2)],
        [T(BODY[8])],
        [U(VERSE_PAIR_HEAD + "1절 - " + VERSE_PAIR_1 + " 4절 - " + VERSE_PAIR_4_BEFORE),
         U(VERSE_PAIR_4_EM, RED), U(VERSE_PAIR_4_AFTER)],
        [T(BODY[9])],
        [R(RED_ONLY)],
        *[[T(t)] for t in BODY[10:16]],
        LINES_LEFT(2),
        [U(LT_TOO_LONG)],                                       # 2쪽 끝에서 3쪽으로 이어지는 밑줄 문단
        [T(BODY[16])],
    ]


# ---------------------------------------------------------------- 배치

PAGE_W, PAGE_H = 595.0, 842.0          # A4
MARGIN_X, MARGIN_TOP, MARGIN_BOTTOM = 62.0, 64.0, 64.0
FONT_SIZE = 13.0
LINE_GAP = 18.0                        # 문단 안 줄 간격 (MuPDF가 한 블록으로 묶는 간격)
PARA_GAP = 12.0                        # 문단 사이 추가 간격 (블록이 나뉘는 간격)
FONT_NAME = "KR"


def _words(chars):
    """[(글자, Style)] → 단어 목록. 단어 = 공백 아닌 글자들 + 뒤따르는 공백."""
    words, cur = [], []
    for ch in chars:
        if ch[0] == " ":
            cur.append(ch)
        else:
            if cur and cur[-1][0] == " ":
                words.append(cur)
                cur = []
            cur.append(ch)
    if cur:
        words.append(cur)
    return words


def _style_runs(chars):
    runs = []
    for c, st in chars:
        if runs and runs[-1][1] == st:
            runs[-1][0] += c
        else:
            runs.append([c, st])
    return runs


class _Writer:
    def __init__(self, underline_style):
        if underline_style not in ("rect", "line"):
            raise ValueError("underline_style must be 'rect' or 'line'")
        self.underline_style = underline_style
        self.font = pymupdf.Font("korea")      # PyMuPDF 안에 들어 있는 CJK 글꼴 (외부 파일 불필요)
        self.doc = pymupdf.open()
        self.page = None
        self.y = None                          # 다음 줄의 기준선

    def new_page(self):
        self.page = self.doc.new_page(width=PAGE_W, height=PAGE_H)
        self.page.insert_font(fontname=FONT_NAME, fontbuffer=self.font.buffer)
        self.y = MARGIN_TOP + self.font.ascender * FONT_SIZE

    def _max_base(self):
        """이 쪽에 놓을 수 있는 마지막 기준선 위치."""
        return PAGE_H - MARGIN_BOTTOM + self.font.descender * FONT_SIZE

    def lines_left(self, n):
        target = self._max_base() - (n - 1) * LINE_GAP - 0.5
        self.y = max(self.y, target)

    def width(self, text):
        return self.font.text_length(text, fontsize=FONT_SIZE)

    def paragraph(self, segments):
        """문단 하나를 쓴다. 글 안의 '\\n'은 강제 줄바꿈(문단 간격 없이 다음 줄)."""
        chars = [(c, st) for text, st in segments for c in text]
        hard_lines, cur_hard = [], []
        for ch in chars:
            if ch[0] == "\n":
                hard_lines.append(cur_hard)
                cur_hard = []
            else:
                cur_hard.append(ch)
        hard_lines.append(cur_hard)
        lines = []
        max_w = PAGE_W - 2 * MARGIN_X
        for hard in hard_lines:
            cur, cur_w = [], 0.0
            for word in _words(hard):
                text = "".join(c for c, _ in word)
                w_visible = self.width(text.rstrip(" "))
                if cur and cur_w + w_visible > max_w:
                    lines.append(cur)
                    cur, cur_w = [], 0.0
                cur += word
                cur_w += self.width(text)
            if cur:
                lines.append(cur)
        for line in lines:
            if self.y > self._max_base():
                self.new_page()
            self.line(line, self.y)
            self.y += LINE_GAP
        self.y += PARA_GAP

    def line(self, chars, base):
        page, asc, desc = self.page, self.font.ascender * FONT_SIZE, -self.font.descender * FONT_SIZE
        placed, x = [], MARGIN_X
        for text, st in _style_runs(chars):
            w = self.width(text)
            placed.append((x, w, text, st))
            x += w
        # 줄 끝 공백에는 형광펜·밑줄을 긋지 않는다
        last = len(placed) - 1
        visible = [self.width(text.rstrip(" ")) if i == last else w for i, (_, w, text, _) in enumerate(placed)]
        # 1) 형광펜은 글자보다 먼저 칠한다
        for (x0, _, _, st), w_vis in zip(placed, visible):
            if st.highlight:
                page.draw_rect(pymupdf.Rect(x0, base - asc * 0.95, x0 + w_vis, base + desc),
                               color=None, fill=YELLOW)
        # 2) 글자
        for x0, _, text, st in placed:
            page.insert_text((x0, base), text, fontname=FONT_NAME, fontsize=FONT_SIZE, color=st.color)
        # 3) 밑줄: 글자 아래 얇은 가로선
        for (x0, _, _, st), w_vis in zip(placed, visible):
            if not st.underline or w_vis <= 0:
                continue
            uy = base + FONT_SIZE * 0.12
            if self.underline_style == "rect":
                page.draw_rect(pymupdf.Rect(x0, uy, x0 + w_vis, uy + 0.6), color=None, fill=st.color)
            else:
                page.draw_line((x0, uy + 0.3), (x0 + w_vis, uy + 0.3), color=st.color, width=0.6)

    def finish(self):
        self.doc.set_metadata({
            "title": "견본 설교 원고 (합성)",
            "creator": "proauto sample_pdf",
            "subject": "자막 추출 시험용으로 지어낸 원고",
        })
        try:
            self.doc.subset_fonts()            # 글꼴을 쓰인 글자만 남겨 파일을 작게 (안 되면 그대로)
        except Exception:
            pass
        data = self.doc.tobytes(garbage=3, deflate=True)
        self.doc.close()
        return data


def make_sample_pdf(underline_style: str = "rect") -> bytes:
    """지어낸 설교 원고 PDF(3쪽)를 bytes로 돌려준다."""
    return _render(manuscript(), underline_style)


def _render(paragraphs, underline_style: str = "rect") -> bytes:
    w = _Writer(underline_style)
    w.new_page()
    for para in paragraphs:
        if isinstance(para, tuple):            # 배치 지시
            cmd, n = para
            if cmd == "page-break":
                w.new_page()
            else:
                w.lines_left(n)
        else:
            w.paragraph(para)
    return w.finish()


# ---------------------------------------------------------------- 성인예배 원고 견본
# 성인예배 원고: 빨간 글씨가 모두 자막, 빨간 글씨 속 밑줄이 강조. 검은 밑줄은 설교자 표시일 뿐 자막이 아니다.
# 머리는 '날짜 예배 설교 / 제목: … / 본문: …', 첫 쪽에 본문이 검은 글씨로 실린다(자막 아님).

ADULT_DATE_LINE = "2026.01.04. 주일예배 설교"
ADULT_SERMON_TITLE = "샘플 설교 제목"
ADULT_PASSAGE = "요한복음 1:1-5"
ADULT_READING = [                        # 첫 쪽 본문 (검은 글씨: 자막 아님)
    "1 처음에 한 목소리가 있었고 그 목소리는 고요한 들판을 깨웠다.",
    "2 그 목소리는 처음부터 들판과 함께 있었다.",
    "3 들판의 모든 것이 그 목소리로 자라났다.",
    "4 그 목소리 안에 살리는 힘이 있어 골짜기마다 등불이 켜졌다.",
    "5 등불이 어둠 속에 비치되 어둠이 그 빛을 덮지 못하였다.",
]
ADULT_HEAD_1 = "첫째, 작은 빛을 따라 걷는 사람"
ADULT_HEAD_2 = "둘째, 함께 걸을 때 길이 열린다"
ADULT_BLACK_UL = "검은 밑줄은 설교자가 읽을 때 쓰는 표시입니다"         # 자막이 되면 안 됨

# '3 …' 한 절 (본문 책·장), 빨간 글씨 속 밑줄 = 강조 (바로 뒤 마침표까지 강조)
ADULT_V3_BEFORE = "3 들판의 모든 것이 그 목소리로 자라났고 "
ADULT_V3_EM = "그 목소리 없이 자란 것은 하나도 없었다"
ADULT_V3 = ADULT_V3_BEFORE + ADULT_V3_EM + "."
# 강제 줄바꿈으로 이어진 두 절
ADULT_V4 = "4 그 목소리 안에 살리는 힘이 있어 골짜기마다 등불이 켜졌다."
ADULT_V5_EM = "등불이 어둠 속에 비치되"
ADULT_V5_AFTER = " 어둠이 그 빛을 덮지 못하였다."
# '[책 장:절, 번역]' 머리 + 절 번호 줄, 마지막 절이 '...'로 끝남 → 2a
ADULT_CITE_HEAD = "[시 23:1-2, 새번역]"
ADULT_CITE_V1 = "1 목자는 양 떼를 푸른 들로 이끌어 쉬게 한다."
ADULT_CITE_V2_EM = "잔잔한 물가"
ADULT_CITE_V2_AFTER = "로 이끌어 목마름을 채운다. ..."
# 머리 뒤에 절 번호 없이 바로 본문
ADULT_CITE2_HEAD = "[롬 12:2] "
ADULT_CITE2_BEFORE = "마음을 새롭게 하여 "
ADULT_CITE2_EM = "무엇이 선한 것인지"
ADULT_CITE2_AFTER = " 분별하라."
# 짧은 빨간 글씨 = 하단자막, 긴 빨간 글씨 = 통자막
ADULT_SHORT = "기다림도 믿음의 한 모습입니다."
ADULT_LONG_BEFORE = "우리는 때때로 너무 바빠서 곁에 있는 사람의 얼굴을 제대로 보지 못합니다. 그러나 잠시 멈추어 서서 숨을 고르면 "
ADULT_LONG_EM = "놓쳤던 작은 친절"
ADULT_LONG_AFTER = ("이 보이기 시작합니다. 이번 한 주는 하루에 한 번씩 멈추어 서서 고마운 이름 하나를 떠올리고, "
                    "그 사람에게 짧은 인사라도 건네 보시기 바랍니다.")
ADULT_NOTE = "(기도)"                     # 빨간 짧은 괄호 = 진행 표시
# 본문(1-5절) 밖의 절 번호 → 성경구절이지만 '확인 필요'
ADULT_V12 = "12 그 목소리를 맞아들인 사람들은 새 이름을 얻었다."


def RU(text):                      # 빨간 글씨 + 밑줄 (성인예배 강조)
    return (text, Style(RED, underline=True))


def adult_manuscript():
    return [
        [T(ADULT_DATE_LINE)],
        [T("제목: " + ADULT_SERMON_TITLE + "\n본문: " + ADULT_PASSAGE)],
        [T("\n".join(ADULT_READING))],
        PAGE_BREAK,
        [T("1. 들어가는 말")],
        [T(BODY[0] + " "), U(ADULT_BLACK_UL), T(". " + BODY[1])],
        [T("2. "), R(ADULT_HEAD_1)],
        [T(BODY[3] + " "), U("작은 시작", BLACK), T("을 기억합시다.")],
        [R(ADULT_V3_BEFORE), RU(ADULT_V3_EM), R(".")],
        [T(BODY[4] + " "), R(ADULT_SHORT), T(" " + BODY[5])],
        [R(IMAGE_ON)],
        [T(BODY[6] + " "), R(IMAGE_OFF)],
        [T("3. "), R(ADULT_HEAD_2)],
        [T(BODY[7])],
        [R(ADULT_V4 + "\n5 "), RU(ADULT_V5_EM), R(ADULT_V5_AFTER)],
        [T(BODY[8])],
        [R(ADULT_CITE_HEAD + "\n" + ADULT_CITE_V1 + "\n2 "), RU(ADULT_CITE_V2_EM), R(ADULT_CITE_V2_AFTER)],
        [R(ADULT_CITE2_HEAD + ADULT_CITE2_BEFORE), RU(ADULT_CITE2_EM), R(ADULT_CITE2_AFTER)],
        [T(BODY[9])],
        [R(ADULT_LONG_BEFORE), RU(ADULT_LONG_EM), R(ADULT_LONG_AFTER)],
        [R(ADULT_NOTE)],
        [R(ADULT_V12)],
        [T(BODY[16])],
    ]


def make_adult_sample_pdf(underline_style: str = "rect") -> bytes:
    """지어낸 성인예배 원고 PDF를 bytes로 돌려준다."""
    return _render(adult_manuscript(), underline_style)


def main(argv=None):
    ap = argparse.ArgumentParser(description="시험용 가짜 설교 원고 PDF를 만듭니다.")
    ap.add_argument("out", help="저장할 PDF 경로")
    ap.add_argument("--underline", choices=("rect", "line"), default="rect",
                    help="밑줄 모양: rect(얇게 칠한 사각형) / line(선)")
    ap.add_argument("--adult", action="store_true", help="성인예배 원고 모양으로 만들기")
    a = ap.parse_args(argv)
    with open(a.out, "wb") as f:
        f.write((make_adult_sample_pdf if a.adult else make_sample_pdf)(a.underline))
    print(a.out)


if __name__ == "__main__":
    main()
