"""견본 번들 없이도 생성기를 돌려 볼 수 있는 합성 견본(.probundle)을 만듭니다.

교회에서 내보낸 견본 번들은 공개 저장소에 넣을 수 없으므로, 데모와 자동 시험에는 이 모듈이
protobuf 클래스로 처음부터 만든 견본을 씁니다. ProPresenter 7(Mac)이 저장하는 필드 구성
(글상자 경계, 글꼴, 문단 정렬, 채우기, 그림자, CocoaRTF 머리 등)을 그대로 따라 만들어서
`ppgen.template.load_template`이 두 견본 슬라이드를 모두 찾고 네 가지 유형(성경구절, 하단자막,
통자막, 이미지)을 모두 만들 수 있습니다.

들어 있는 것:
- cue 그룹 1개
- 하단자막 견본: 슬라이드 + 청중 외형 "하단광고" (하단 바 도형, 65pt 가운데 정렬 글상자 한 줄)
- 성경구절 견본: 슬라이드 + 청중 외형 "통자막" + 배경 이미지 미디어 작업
  (위쪽 제목 60pt, 아래쪽 본문 63pt, 왼쪽 정렬)
- 배경 이미지: 64x36 종이색 PNG (코드로 생성)

    python -m ppgen.sample_template 출력/샘플견본.probundle
"""
from __future__ import annotations

import struct
import sys
import tempfile
import uuid as _uuid
import zlib
from pathlib import Path
from urllib.parse import quote

from . import proto  # noqa: F401  (sys.path 설정)
import action_pb2  # type: ignore  # noqa: E402
import alphaType_pb2  # type: ignore  # noqa: E402
import applicationInfo_pb2  # type: ignore  # noqa: E402
import cue_pb2  # type: ignore  # noqa: E402
import graphicsData_pb2  # type: ignore  # noqa: E402
import presentation_pb2  # type: ignore  # noqa: E402
import url_pb2  # type: ignore  # noqa: E402

from .bundle import Bundle, write_bundle
from .config import DEFAULTS
from .rtf import encode_text

Action = action_pb2.Action
AppInfo = applicationInfo_pb2.ApplicationInfo
Cue = cue_pb2.Cue
Graphics = graphicsData_pb2.Graphics
Presentation = presentation_pb2.Presentation
URL = url_pb2.URL
Attributes = Graphics.Text.Attributes

PRESENTATION_NAME = "샘플견본"
PRO_NAME = PRESENTATION_NAME + ".pro"
CANVAS = (1920.0, 1080.0)

# ProPresenter는 미디어를 "<쇼 폴더>/Media/Assets/<파일>"에 두고, 번들 안 경로(arcname)로는
# file:// URL의 경로 부분을 그대로 씁니다 (save.collect_media / save._url_to_arc 참고).
SHOW_ROOT = "/Users/Shared/ProPresenter"
BACKGROUND_NAME = "sample_background.png"
BACKGROUND_REL = "Media/Assets/" + BACKGROUND_NAME
BACKGROUND_ARC = SHOW_ROOT + "/" + BACKGROUND_REL
BACKGROUND_URL = "file://" + quote(BACKGROUND_ARC)
BACKGROUND_SIZE = (64, 36)
PAPER_RGB = (246, 241, 229)

FONT_NAME = "AppleSDGothicNeo-Bold"
FONT_FAMILY = "Apple SD Gothic Neo"

# 견본 글자 (빌드할 때 모두 바뀜)
LOWER_THIRD_TEXT = "하단자막 견본"
VERSE_TITLE_TEXT = "견본서 1:1"
VERSE_BODY_LINES = ["1. 성경구절 견본 글상자입니다.", "    둘째 줄은 공백 네 칸으로 들여 씁니다."]

# 글상자 위치·크기 (1920x1080 기준). build.py의 VERSE_LINE_H / LT_TWO_LINES와 같은 기준
LOWER_THIRD_BOUNDS = (46.6, 876.4, 1826.8, 106.5)
LOWER_BAR_BOUNDS = (0.0, 820.0, 1920.0, 260.0)
VERSE_TITLE_BOUNDS = (189.0, 177.0, 1731.0, 82.0)
VERSE_BODY_BOUNDS = (189.0, 270.0, 1542.0, 10.6 + 93.3 * len(VERSE_BODY_LINES))


# ---------------------------------------------------------------- small helpers
def _new_uuid() -> str:
    return str(_uuid.uuid4()).upper()


def _look_uuid(name: str) -> str:
    """청중 외형 참조 ID. 같은 이름이면 늘 같은 값이 되도록 이름에서 만듦."""
    return str(_uuid.uuid5(_uuid.NAMESPACE_URL, "proauto:audience-look:" + name)).upper()


def _png(width: int, height: int, rgb: tuple[int, int, int]) -> bytes:
    """외부 라이브러리 없이 만드는 RGB PNG. 위에서 아래로 아주 옅게 어두워지는 종이색."""
    rows = []
    for y in range(height):
        shade = round(8 * y / max(1, height - 1))
        px = bytes(max(0, c - shade) for c in rgb)
        rows.append(b"\x00" + px * width)
    raw = b"".join(rows)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9))
            + chunk(b"IEND", b""))


def background_png() -> bytes:
    return _png(*BACKGROUND_SIZE, PAPER_RGB)


def _rtf(lines: list[str], *, size_pt: float, center: bool, title: bool) -> bytes:
    """ProPresenter(Mac)가 쓰는 CocoaRTF 형식(cp949, AppleSDGothicNeo-Bold, 검은 글씨)."""
    if title:
        pard = "\\pard\\pardeftab1680\\pardirnatural\\partightenfactor0\n"
        run = "\\f0\\b\\fs%d \\cf2 \\CocoaLigature0 " % round(size_pt * 2)
    else:
        pard = ("\\pard\\pardeftab1680\\slleading350\\pardirnatural%s\\partightenfactor0\n"
                % ("\\qc" if center else ""))
        run = "\\f0\\b\\fs%d \\cf2 \\kerning1\\expnd4\\expndtw20\n" % round(size_pt * 2)
    head = ("{\\rtf1\\ansi\\ansicpg949\\cocoartf2761\n"
            "\\cocoatextscaling0\\cocoaplatform0{\\fonttbl\\f0\\fnil\\fcharset129 " + FONT_NAME + ";}\n"
            "{\\colortbl;\\red255\\green255\\blue255;\\red0\\green0\\blue0;}\n"
            "{\\*\\expandedcolortbl;;\\cssrgb\\c0\\c0\\c0;}\n"
            "\\deftab1680\n")
    body = "\\\n".join(encode_text(t) for t in lines)
    return (head + pard + "\n" + run + body + "}").encode("latin-1")


_EMPTY_RTF = (b"{\\rtf1\\ansi\\ansicpg949\\cocoartf2761\n\\cocoatextscaling0\\cocoaplatform0{\\fonttbl}\n"
              b"{\\colortbl;\\red255\\green255\\blue255;}\n{\\*\\expandedcolortbl;;}\n}")


def _set_rgba(c, r=0.0, g=0.0, b=0.0, a=1.0) -> None:
    c.red, c.green, c.blue, c.alpha = r, g, b, a
    c.SetInParent()


def _set_bounds(el, x: float, y: float, w: float, h: float) -> None:
    el.bounds.origin.x, el.bounds.origin.y = x, y
    el.bounds.size.width, el.bounds.size.height = w, h
    el.bounds.origin.SetInParent()


def _rect_path(path) -> None:
    path.closed = True
    for x, y in ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)):
        p = path.points.add()
        for pt in (p.point, p.q0, p.q1):
            pt.x, pt.y = x, y
            pt.SetInParent()
    path.shape.type = Graphics.Path.Shape.TYPE_RECTANGLE


def _drop_shadow(sh, *, grey: float = 0.0, opacity: float = 0.75, enable: bool = False) -> None:
    sh.angle, sh.offset, sh.radius = 315.0, 5.0, 5.0
    _set_rgba(sh.color, grey, grey, grey, 1.0)
    sh.opacity = opacity
    if enable:
        sh.enable = True


def _base_element(se, name: str, bounds) -> object:
    """모든 슬라이드 요소에 ProPresenter가 넣는 공통 필드 (경계, 경로, 테두리, 그림자, 깃털)."""
    el = se.element
    el.uuid.string = _new_uuid()
    if name:
        el.name = name
    _set_bounds(el, *bounds)
    el.opacity = 1.0
    _rect_path(el.path)
    el.stroke.width = 3.0
    _set_rgba(el.stroke.color, 1.0, 1.0, 1.0, 1.0)
    _drop_shadow(el.shadow)
    el.feather.radius = 0.05
    el.text_line_mask.SetInParent()
    se.text_scroller.scroll_rate = 0.5
    se.text_scroller.should_repeat = True
    se.text_scroller.repeat_distance = 0.05
    return el


def _text_element(slide, lines: list[str], bounds, *, size_pt: float, center: bool,
                  title: bool = False):
    """글상자 하나 (글꼴 AppleSDGothicNeo-Bold, 검은 글씨, 옅은 회색 글자 그림자)."""
    se = slide.elements.add()
    el = _base_element(se, lines[0].strip(), bounds)
    # 글상자 채우기는 꺼 둔 상태(enable 없음)로 색만 들어 있음 (ProPresenter 기본값)
    _set_rgba(el.fill.color, 0.11764706, 0.5647059, 1.0, 1.0)
    t = el.text
    a = t.attributes
    a.font.name = FONT_NAME
    a.font.size = float(size_pt)
    a.font.bold = True
    a.font.family = FONT_FAMILY
    _set_rgba(a.text_solid_fill, 0.0, 0.0, 0.0, 1.0)
    a.underline_style.SetInParent()
    ps = a.paragraph_style
    ps.alignment = Attributes.ALIGNMENT_CENTER if center else Attributes.ALIGNMENT_LEFT
    ps.line_height_multiple = 1.0
    if not title:
        ps.line_spacing = 17.5
    ps.default_tab_interval = 84.0
    ps.text_list.SetInParent()
    if title:
        a.ligature_style = Attributes.LIGATURE_STYLE_NONE
    else:
        a.kerning = 1.0
    a.strikethrough_style.SetInParent()
    _drop_shadow(t.shadow, grey=0.66667, opacity=0.6, enable=True)
    t.rtf_data = _rtf(lines, size_pt=size_pt, center=center, title=title)
    t.scale_behavior = Graphics.Text.SCALE_BEHAVIOR_ADJUST_CONTAINER_HEIGHT
    t.margins.SetInParent()
    t.is_superscript_standardized = True
    t.transformDelimiter = "  \u2022  "
    _set_rgba(t.chord_pro.color, 0.0, 0.0, 0.0, 1.0)
    se.info = 3  # INFO_IS_TEMPLATE_ELEMENT | INFO_IS_TEXT_ELEMENT
    return se


def _shape_element(slide, name: str, bounds, rgba) -> object:
    """글자 없는 도형 (하단 바). 빈 RTF라서 생성기는 글상자로 보지 않음."""
    se = slide.elements.add()
    el = _base_element(se, name, bounds)
    _set_rgba(el.fill.color, *rgba)
    el.fill.enable = True
    t = el.text
    a = t.attributes
    a.font.name = "HelveticaNeue"
    a.font.size = 42.0
    a.font.family = "Helvetica Neue"
    _set_rgba(a.text_solid_fill, 1.0, 1.0, 1.0, 1.0)
    a.underline_style.SetInParent()
    a.paragraph_style.alignment = Attributes.ALIGNMENT_CENTER
    a.paragraph_style.line_height_multiple = 1.0
    a.paragraph_style.default_tab_interval = 84.0
    a.paragraph_style.text_list.SetInParent()
    a.strikethrough_style.SetInParent()
    a.ligature_style = Attributes.LIGATURE_STYLE_NONE
    _drop_shadow(t.shadow)
    t.rtf_data = _EMPTY_RTF
    t.vertical_alignment = Graphics.Text.VERTICAL_ALIGNMENT_MIDDLE
    t.margins.SetInParent()
    t.is_superscript_standardized = True
    t.transformDelimiter = "  \u2022  "
    _set_rgba(t.chord_pro.color, 0.993, 0.76, 0.032, 1.0)
    se.info = 1  # INFO_IS_TEMPLATE_ELEMENT
    return se


def _new_cue(pres, name: str):
    cue = pres.cues.add()
    cue.uuid.string = _new_uuid()
    cue.name = name
    cue.completion_action_type = Cue.COMPLETION_ACTION_TYPE_LAST
    cue.hot_key.SetInParent()
    cue.isEnabled = True
    return cue


def _slide_action(cue):
    act = cue.actions.add()
    act.uuid.string = _new_uuid()
    act.isEnabled = True
    act.type = Action.ACTION_TYPE_PRESENTATION_SLIDE
    ps = act.slide.presentation
    ps.chord_chart.platform = URL.PLATFORM_MACOS
    slide = ps.base_slide
    _set_rgba(slide.background_color, 0.0, 0.0, 0.0, 1.0)
    slide.size.width, slide.size.height = CANVAS
    slide.uuid.string = _new_uuid()
    return slide


def _look_action(cue, look: str) -> None:
    act = cue.actions.add()
    act.uuid.string = _new_uuid()
    act.name = look
    act.isEnabled = True
    act.type = Action.ACTION_TYPE_AUDIENCE_LOOK
    ident = act.audience_look.identification
    ident.parameter_uuid.string = _look_uuid(look)
    ident.parameter_name = look


def _set_file_url(u) -> None:
    u.absolute_string = BACKGROUND_URL
    u.platform = URL.PLATFORM_MACOS
    u.local.root = URL.LocalRelativePath.ROOT_SHOW
    u.local.path = BACKGROUND_REL


def _media_action(cue) -> None:
    act = cue.actions.add()
    act.uuid.string = _new_uuid()
    act.isEnabled = True
    act.type = Action.ACTION_TYPE_MEDIA
    el = act.media.element
    el.uuid.string = _new_uuid()
    _set_file_url(el.url)
    el.metadata.SetInParent()
    d = el.image.drawing
    d.natural_size.width, d.natural_size.height = (float(v) for v in BACKGROUND_SIZE)
    d.custom_image_bounds.origin.SetInParent()
    d.custom_image_bounds.size.SetInParent()
    d.crop_insets.SetInParent()
    d.alpha_type = alphaType_pb2.ALPHA_TYPE_STRAIGHT
    _set_file_url(el.image.file.local_url)
    act.media.audio.SetInParent()


# ---------------------------------------------------------------- public API
def build_sample_presentation(*, lower_third_look: str | None = None,
                              fullscreen_look: str | None = None):
    """합성 견본 Presentation (protobuf 메시지)."""
    lower_third_look = lower_third_look or DEFAULTS["looks"]["lower_third"]
    fullscreen_look = fullscreen_look or DEFAULTS["looks"]["fullscreen"]

    pres = Presentation()
    ai = pres.application_info
    ai.platform = AppInfo.PLATFORM_MACOS
    ai.platform_version.major_version = 14
    ai.application = AppInfo.APPLICATION_PROPRESENTER
    ai.application_version.major_version = 18
    ai.application_version.minor_version = 4
    pres.uuid.string = _new_uuid()
    pres.name = PRESENTATION_NAME
    _set_rgba(pres.background.color, 0.0, 0.0, 0.0, 1.0)
    pres.chord_chart.platform = URL.PLATFORM_MACOS
    pres.ccli.SetInParent()
    pres.timeline.duration = 300.0

    # 하단자막 견본: 하단 바 + 한 줄 글상자 (65pt, 가운데)
    lt = _new_cue(pres, "하단자막 견본")
    slide = _slide_action(lt)
    _shape_element(slide, "하단 바", LOWER_BAR_BOUNDS, (1.0, 1.0, 1.0, 0.85))
    _text_element(slide, [LOWER_THIRD_TEXT], LOWER_THIRD_BOUNDS, size_pt=65, center=True)
    _look_action(lt, lower_third_look)

    # 성경구절 견본: 제목(60pt) + 본문(63pt), 왼쪽 정렬, 배경 이미지
    vs = _new_cue(pres, "성경구절 견본")
    slide = _slide_action(vs)
    _text_element(slide, [VERSE_TITLE_TEXT], VERSE_TITLE_BOUNDS, size_pt=60, center=False, title=True)
    _text_element(slide, VERSE_BODY_LINES, VERSE_BODY_BOUNDS, size_pt=63, center=False)
    _look_action(vs, fullscreen_look)
    _media_action(vs)

    grp = pres.cue_groups.add()
    grp.group.uuid.string = _new_uuid()
    grp.group.hotKey.SetInParent()
    for cue in pres.cues:
        grp.cue_identifiers.add().string = cue.uuid.string
    return pres


def build_sample_bundle(*, lower_third_look: str | None = None,
                        fullscreen_look: str | None = None) -> Bundle:
    """합성 견본 번들: 샘플견본.pro + 배경 이미지 하나."""
    pres = build_sample_presentation(lower_third_look=lower_third_look, fullscreen_look=fullscreen_look)
    return Bundle(pro_name=PRO_NAME, pro_bytes=pres.SerializeToString(),
                  media={BACKGROUND_ARC: background_png()})


def sample_bundle_bytes(**kwargs) -> bytes:
    """합성 견본을 .probundle(ZIP) 파일 내용으로."""
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / (PRESENTATION_NAME + ".probundle")
        write_bundle(p, build_sample_bundle(**kwargs))
        return p.read_bytes()


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    out = Path(argv[0]) if argv else Path(PRESENTATION_NAME + ".probundle")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(sample_bundle_bytes())
    print(f"합성 견본을 만들었습니다: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
