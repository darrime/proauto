"""견본(교회 번들)에서 유형별 견본 슬라이드를 찾습니다.

- 하단자막(lower_third): 청중 외형이 하단자막용(기본 "하단광고")이고 첫 글상자의 글자가 한 줄인 슬라이드
  (안 쓰는 글상자가 뒤에 더 있어도 됨. 글자는 첫 글상자에만 넣음)
- 성경구절(verse): 청중 외형이 통자막용(기본 "통자막")이고 글상자가 2개(제목, 본문)인 슬라이드
- 통자막(full_text): 성경구절 견본에서 제목 글상자를 뺀 것
- 이미지(image): 성경구절 견본에서 글상자를 모두 뺀 것 (배경 미디어 작업을 이미지로 바꿔 씀)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from . import proto  # noqa: F401  (sys.path 설정)
import presentation_pb2  # type: ignore  # noqa: E402

from .bundle import Bundle
from .rtf import expanded_color_entries, rtf_plain_lines

Presentation = presentation_pb2.Presentation
KINDS = ("verse", "lower_third", "full_text", "image")


class TemplateError(Exception):
    pass


def display_order(pres) -> list:
    """ProPresenter 화면 순서(cue_groups 순서)대로 cue 목록."""
    by_id = {c.uuid.string: c for c in pres.cues}
    seen, out = set(), []
    for g in pres.cue_groups:
        for u in g.cue_identifiers:
            c = by_id.get(u.string)
            if c is not None and u.string not in seen:
                out.append(c)
                seen.add(u.string)
    for c in pres.cues:
        if c.uuid.string not in seen:
            out.append(c)
    return out


def slide_of(cue):
    for a in cue.actions:
        if a.WhichOneof("ActionTypeData") == "slide":
            return a.slide.presentation.base_slide
    return None


def look_name(cue) -> str | None:
    for a in cue.actions:
        if a.WhichOneof("ActionTypeData") == "audience_look":
            return a.audience_look.identification.parameter_name
    return None


def is_text_element(slide_element) -> bool:
    el = slide_element.element
    if el.HasField("fill") and el.fill.WhichOneof("FillType") == "media":
        return False
    return el.HasField("text") and b"\\f0" in el.text.rtf_data


def text_elements(slide) -> list:
    return [e for e in slide.elements if is_text_element(e)]


def media_actions(cue) -> list:
    return [a for a in cue.actions if a.WhichOneof("ActionTypeData") == "media"]


@dataclass
class Template:
    presentation: object
    bundle: Bundle
    cfg: dict
    protos: dict = field(default_factory=dict)       # kind -> Cue (원본, 수정 금지)
    color_hints: dict = field(default_factory=dict)  # #RRGGBB -> expandedcolortbl 항목

    def prototype(self, kind: str):
        """유형별 견본 cue의 복사본. full_text는 제목을, image는 글상자를 모두 뺀 상태."""
        if kind not in KINDS:
            raise TemplateError(f"알 수 없는 자막 유형: {kind}")
        base_kind = "lower_third" if kind == "lower_third" else "verse"
        cue = type(self.protos[base_kind])()
        cue.CopyFrom(self.protos[base_kind])
        slide = slide_of(cue)
        if kind == "full_text":
            title, _body = verse_boxes(slide)
            _remove_element(slide, title)
        elif kind == "image":
            for e in list(text_elements(slide)):
                _remove_element(slide, e)
        return cue


def verse_boxes(slide):
    """성경구절 슬라이드의 (제목, 본문) 글상자. 위쪽에 있는 것이 제목."""
    tes = text_elements(slide)
    if len(tes) < 2:
        raise TemplateError("성경구절 견본에 글상자가 2개 있어야 합니다")
    tes = sorted(tes, key=lambda e: e.element.bounds.origin.y)
    return tes[0], tes[-1]


def _remove_element(slide, target) -> None:
    for i, e in enumerate(slide.elements):
        if e is target or e.element.uuid.string == target.element.uuid.string:
            del slide.elements[i]
            return


def load_template(bundle: Bundle, cfg: dict) -> Template:
    pres = Presentation()
    try:
        pres.ParseFromString(bundle.pro_bytes)
    except Exception as exc:  # protobuf DecodeError
        raise TemplateError(f"견본 .pro 파일을 읽지 못했습니다: {exc}") from exc
    lower_look = cfg["looks"]["lower_third"]
    full_look = cfg["looks"]["fullscreen"]
    protos: dict = {}
    hints: dict = {}
    for cue in display_order(pres):
        slide = slide_of(cue)
        if slide is None:
            continue
        tes = text_elements(slide)
        for e in tes:
            hints.update(expanded_color_entries(e.element.text.rtf_data))
        look = look_name(cue)
        # 하단자막 견본: 첫 글상자(바뀌는 글자)가 한 줄. 뒤에 안 쓰는 글상자가 더 붙어 있어도 됨
        # (예: 바 뒤에 가려진 지난 문구 글상자). 글자는 첫 글상자에만 넣습니다.
        if "lower_third" not in protos and look == lower_look and tes:
            if len(rtf_plain_lines(tes[0].element.text.rtf_data)) == 1:
                protos["lower_third"] = cue
        if "verse" not in protos and look == full_look and len(tes) == 2 and media_actions(cue):
            protos["verse"] = cue
    missing = [k for k in ("lower_third", "verse") if k not in protos]
    if missing:
        names = {"lower_third": f"하단자막(외형 '{lower_look}', 한 줄)",
                 "verse": f"성경구절(외형 '{full_look}', 글상자 2개, 배경 이미지)"}
        raise TemplateError("견본 번들에서 다음 견본 슬라이드를 찾지 못했습니다: "
                            + ", ".join(names[k] for k in missing))
    return Template(presentation=pres, bundle=bundle, cfg=cfg, protos=protos, color_hints=hints)
