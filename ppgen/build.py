"""중간 결과(proauto.subtitles/v1)로 ProPresenter 프레젠테이션을 만듭니다.

자막 페이지마다 유형별 견본 cue를 복사하고, 고유 ID를 새로 붙이고, 글자만 바꿉니다.
청중 외형(통자막/하단광고), 배경 이미지, 하단 바는 견본에서 그대로 따라옵니다.
"""
from __future__ import annotations

import re
import struct
import uuid as _uuid
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote, unquote

from . import proto  # noqa: F401
import presentation_pb2  # type: ignore  # noqa: E402

from .config import emphasis_hex
from .rtf import Line, build_rtf, rtf_plain_lines
from .template import (Template, media_actions, slide_of, text_elements, verse_boxes)

Presentation = presentation_pb2.Presentation

# 교회 번들에서 잰 글상자 크기 (1920x1080 기준). theme.json에 값이 있으면 그 값을 씁니다.
VERSE_LINE_H = 93.3      # 성경구절 본문 한 줄 높이 (63pt)          theme.verse.line_height_px
VERSE_PAD_H = 10.6       #                                          theme.verse.pad_px
VERSE_FONT_PT = 63.0     # VERSE_LINE_H를 잰 글자 크기              theme.verse.font_size
LT_TWO_LINES = (841.0, 203.0)  # 하단자막 2줄일 때 (y, 높이)        theme.lower_third.two_line_box
LT_STEP = 97.0                 # 하단자막 줄이 늘 때마다 위로 늘리는 양  theme.lower_third.line_step
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".heic", ".gif", ".bmp", ".tif", ".tiff", ".webp")


@dataclass
class BuildResult:
    presentation: object
    new_media: dict[str, bytes] = field(default_factory=dict)  # 번들 arcname → 내용
    warnings: list[str] = field(default_factory=list)
    slides: list[dict] = field(default_factory=list)  # cue마다 {item_id, kind, page, text}


# ---------------------------------------------------------------- helpers
def new_uuid() -> str:
    return str(_uuid.uuid4()).upper()


def regen_uuids(msg) -> None:
    """메시지 안의 `uuid`(rv.data.UUID) 필드를 모두 새 값으로. parameter_uuid 같은 참조는 그대로."""
    for f, v in msg.ListFields():
        mt = f.message_type
        if mt is None:
            continue
        if mt.GetOptions().map_entry:
            for k in v:
                if hasattr(v[k], "ListFields"):
                    regen_uuids(v[k])
            continue
        if f.name == "uuid" and mt.full_name == "rv.data.UUID":
            if f.is_repeated:
                for x in v:
                    x.string = new_uuid()
            else:
                v.string = new_uuid()
            continue
        if f.is_repeated:
            for x in v:
                regen_uuids(x)
        else:
            regen_uuids(v)


def _verse_metrics(theme: dict) -> tuple[float, float, float]:
    """(본문 한 줄 높이, 위아래 여백, 그 높이를 잰 글자 크기)."""
    vt = (theme or {}).get("verse") or {}
    return (float(vt.get("line_height_px", VERSE_LINE_H)), float(vt.get("pad_px", VERSE_PAD_H)),
            float(vt.get("font_size", VERSE_FONT_PT)) if "line_height_px" in vt else VERSE_FONT_PT)


def _lt_metrics(theme: dict) -> tuple[float, float, float]:
    """하단자막 2줄일 때 (y, 높이)와 한 줄 늘 때마다 위로 늘리는 양."""
    lt = (theme or {}).get("lower_third") or {}
    y2, h2 = lt.get("two_line_box") or LT_TWO_LINES
    return float(y2), float(h2), float(lt.get("line_step", LT_STEP))


def _runs(line) -> Line:
    return [(r.get("text", ""), bool(r.get("em"))) for r in line]


def _align_enum(el, name: str) -> int:
    ps = el.text.attributes.paragraph_style
    enum = ps.DESCRIPTOR.fields_by_name["alignment"].enum_type
    return enum.values_by_name["ALIGNMENT_" + name.upper()].number


def _set_text(se, lines: list[Line], emph: str, tpl: Template, *, font_size_pt=None, align=None) -> None:
    el = se.element
    el.text.rtf_data = build_rtf(el.text.rtf_data, lines, emph, font_size_pt=font_size_pt,
                                 align=align, color_hints=tpl.color_hints)
    if font_size_pt is not None:
        el.text.attributes.font.size = float(font_size_pt)
    if align is not None:
        el.text.attributes.paragraph_style.alignment = _align_enum(el, align)


def image_size(blob: bytes) -> tuple[int, int] | None:
    if blob[:8] == b"\x89PNG\r\n\x1a\n" and len(blob) >= 24:
        return struct.unpack(">II", blob[16:24])
    if blob[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(blob):
            if blob[i] != 0xFF:
                i += 1
                continue
            marker = blob[i + 1]
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                i += 2
                continue
            seg = struct.unpack(">H", blob[i + 2:i + 4])[0]
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                h, w = struct.unpack(">HH", blob[i + 5:i + 9])
                return w, h
            i += 2 + seg
    return None


# ---------------------------------------------------------------- slide builders
def _verse_lines(page: dict, theme: dict, cfg: dict) -> list[Line]:
    vt = theme.get("verse") or {}
    fmt = vt.get("number_format", "{num}. ")
    indent = vt.get("continuation_indent", cfg["continuation_indent"])
    if indent == "auto":  # 절 번호 폭에 맞춘 들여쓰기는 B단계가 절마다 "indent"로 넣어 둠
        indent = cfg["continuation_indent"]
    policy = str(cfg["verse_blank_line"]).replace("_", "")
    out: list[Line] = []
    prev = None
    for v in page.get("verses", []):
        num = v.get("num")
        if out and "blank_before" in v:
            # B단계가 빈 줄 규칙을 이미 적용해 둔 경우 그대로 따름
            if v.get("blank_before"):
                out.append([])
        elif out:
            blank = policy == "always"
            if policy == "nonconsecutive":
                try:
                    p_m = re.match(r"^(\d+)", str(prev).strip()) if prev is not None else None
                    n_m = re.match(r"^(\d+)", str(num).strip()) if num is not None else None
                    blank = p_m is None or n_m is None or int(n_m.group(1)) != int(p_m.group(1)) + 1
                except (TypeError, ValueError):
                    blank = True
            if blank:
                out.append([])
        lines = v.get("lines") or [[{"text": v.get("text", ""), "em": False}]]
        for i, line in enumerate(lines):
            prefix = fmt.format(num=num) if (i == 0 and not v.get("continued")) else v.get("indent", indent)
            out.append([(prefix, False)] + _runs(line))
        prev = num
    return out


def _make_verse(tpl, item, page, theme, cfg, emph):
    cue = tpl.prototype("verse")
    slide = slide_of(cue)
    title, body = verse_boxes(slide)
    _set_text(title, [[(item.get("title") or "", False)]], emph, tpl)
    lines = _verse_lines(page, theme, cfg)
    _set_text(body, lines, emph, tpl)
    line_h, pad_h, _pt = _verse_metrics(theme)
    body.element.bounds.size.height = pad_h + line_h * max(1, len(lines))
    return cue, [item.get("title") or ""] + _plain(lines)


def _make_lower_third(tpl, item, page, theme, cfg, emph):
    cue = tpl.prototype("lower_third")
    slide = slide_of(cue)
    box = text_elements(slide)[0]
    lines = [_runs(ln) for ln in page.get("lines", [])]
    _set_text(box, lines, emph, tpl)
    n = len(lines)
    if n >= 2:
        y2, h2, step = _lt_metrics(theme)
        box.element.bounds.origin.y = y2 - step * (n - 2)
        box.element.bounds.size.height = h2 + step * (n - 2)
    return cue, _plain(lines)


def _make_full_text(tpl, lines: list[Line], theme, cfg, emph):
    cue = tpl.prototype("full_text")
    slide = slide_of(cue)
    box = text_elements(slide)[0]
    ft = theme.get("full_text") or {}
    size = float(ft.get("font_size", 55))
    align = ft.get("alignment", "left")
    _set_text(box, lines, emph, tpl, font_size_pt=size, align=align)
    canvas_w = slide.size.width or 1920.0
    canvas_h = slide.size.height or 1080.0
    w = float(ft.get("box_width") or box.element.bounds.size.width)
    if w <= canvas_w:
        box.element.bounds.origin.x = (canvas_w - w) / 2
        box.element.bounds.size.width = w
    verse_line_h, pad_h, verse_pt = _verse_metrics(theme)
    line_h = verse_line_h * size / verse_pt
    h = pad_h + line_h * max(1, len(lines))
    box.element.bounds.size.height = h
    box.element.bounds.origin.y = max(0.0, (canvas_h - h) / 2)
    return cue, _plain(lines)


def _find_image(item: dict, images_dir: Path | None) -> tuple[Path | None, list[str]]:
    img = item.get("image") or {}
    slot = img.get("slot") or (item.get("pages") or [{}])[0].get("slot") or "그림"
    tried = []
    f = img.get("file")
    if f:
        p = Path(f)
        cands = [p] if p.is_absolute() else ([images_dir / p] if images_dir else []) + [p]
        for c in cands:
            tried.append(str(c))
            if c.is_file():
                return c, tried
    if images_dir and images_dir.is_dir():
        for c in sorted(images_dir.iterdir()):
            if c.stem == slot and c.suffix.lower() in IMAGE_EXTS:
                return c, tried
    return None, tried


def _make_image(tpl, item, image_path: Path, new_media: dict, warnings: list):
    cue = tpl.prototype("image")
    acts = media_actions(cue)
    act = acts[0]
    el = act.media.element
    blob = image_path.read_bytes()
    name = image_path.name
    old_url = el.url.absolute_string
    url_prefix = old_url.rsplit("/", 1)[0] + "/"
    path_prefix = el.url.local.path.rsplit("/", 1)[0] + "/" if "/" in el.url.local.path else "Media/Assets/"
    new_url = url_prefix + quote(name)
    for u in (el.url, el.image.file.local_url):
        u.absolute_string = new_url
        if u.HasField("local"):
            u.local.path = path_prefix + name
    d = el.image.drawing
    size = image_size(blob)
    if size:
        d.natural_size.width, d.natural_size.height = float(size[0]), float(size[1])
    else:
        d.natural_size.width, d.natural_size.height = 1920.0, 1080.0
        warnings.append(f"이미지 크기를 읽지 못했습니다(1920x1080으로 가정): {name}")
    # ProPresenter의 '스케일+블러' = 맞춤(FIT) + 빈 곳을 흐린 이미지로 채움(is_blurred)
    d.scale_behavior = d.DESCRIPTOR.fields_by_name["scale_behavior"].enum_type.values_by_name["SCALE_BEHAVIOR_FIT"].number
    d.is_blurred = True
    arc_dir = unquote(old_url[len("file://"):]).rsplit("/", 1)[0] if old_url.startswith("file://") else ""
    new_media[f"{arc_dir}/{name}"] = blob
    return cue, [f"[이미지] {name}"]


def presentation_name(template: Template, cfg: dict) -> str:
    """설정의 이름 > 견본 프레젠테이션 이름 > 견본 .pro 파일 이름 > "설교자막"."""
    if cfg.get("presentation_name"):
        return cfg["presentation_name"]
    if template.presentation.name:
        return template.presentation.name
    stem = (template.bundle.pro_name or "").rsplit(".", 1)[0]
    return stem or "설교자막"


def _plain(lines: list[Line]) -> list[str]:
    return ["".join(t for t, _ in ln) for ln in lines]


# ---------------------------------------------------------------- main
def build_presentation(subs: dict, template: Template, theme: dict, cfg: dict,
                       images_dir: Path | None = None) -> BuildResult:
    theme = theme or {}
    emph = emphasis_hex(theme, cfg)
    images_dir = Path(images_dir) if images_dir else None
    pres = Presentation()
    pres.CopyFrom(template.presentation)
    del pres.cues[:]
    del pres.cue_groups[:]
    if pres.HasField("timeline"):
        del pres.timeline.cues[:]
        del pres.timeline.cues_v2[:]
    pres.uuid.string = new_uuid()
    pres.name = presentation_name(template, cfg)

    result = BuildResult(presentation=pres)
    section_label = {s.get("id"): s.get("label") or s.get("id") for s in subs.get("sections", [])}
    cue_sections: list[str] = []

    for item in subs.get("items", []):
        kind = item.get("kind")
        pages = item.get("pages") or []
        for pi, page in enumerate(pages):
            if kind == "verse":
                cue, text = _make_verse(template, item, page, theme, cfg, emph)
            elif kind == "lower_third":
                if not page.get("lines"):
                    result.warnings.append(f"{item.get('id')}: 빈 하단자막 페이지를 건너뜀")
                    continue
                cue, text = _make_lower_third(template, item, page, theme, cfg, emph)
            elif kind == "full_text":
                lines = [_runs(ln) for ln in page.get("lines", [])]
                cue, text = _make_full_text(template, lines, theme, cfg, emph)
            elif kind == "image":
                path, tried = _find_image(item, images_dir)
                slot = (item.get("image") or {}).get("slot") or page.get("slot") or "그림"
                if path is None:
                    if cfg.get("image_placeholder"):
                        msg = f"{item.get('id')}: '{slot}' 이미지 파일이 없어 '넣을 자리' 슬라이드를 만들었습니다"
                    else:
                        msg = f"{item.get('id')}: '{slot}' 이미지 파일이 없어 슬라이드를 만들지 않았습니다"
                    if tried:
                        msg += " (찾아본 경로: " + ", ".join(tried) + ")"
                    result.warnings.append(msg)
                    if not cfg.get("image_placeholder"):
                        continue
                    cue, text = _make_full_text(template, [[(f"{slot} 넣을 자리", False)]], theme, cfg, emph)
                else:
                    cue, text = _make_image(template, item, path, result.new_media, result.warnings)
            else:
                result.warnings.append(f"{item.get('id')}: 알 수 없는 유형 '{kind}' 건너뜀")
                continue
            regen_uuids(cue)
            cue.name = ""
            pres.cues.add().CopyFrom(cue)
            cue_sections.append(item.get("section") or "")
            result.slides.append({"item_id": item.get("id"), "kind": kind, "page": pi + 1,
                                  "text": "\n".join(text)})

    _build_groups(pres, template, cue_sections, section_label, cfg)
    return result


def _build_groups(pres, template: Template, cue_sections, section_label, cfg) -> None:
    shape = template.presentation.cue_groups[0] if template.presentation.cue_groups else None

    def new_group(name: str):
        g = pres.cue_groups.add()
        if shape is not None:
            g.CopyFrom(shape)
            del g.cue_identifiers[:]
        g.group.uuid.string = new_uuid()
        g.group.name = name
        return g

    if cfg.get("group_by_section"):
        current_key, g = object(), None
        for cue, sec in zip(pres.cues, cue_sections):
            if sec != current_key:
                g = new_group(section_label.get(sec, sec) or "")
                current_key = sec
            g.cue_identifiers.add().string = cue.uuid.string
    else:
        g = new_group(shape.group.name if shape is not None else "")
        for cue in pres.cues:
            g.cue_identifiers.add().string = cue.uuid.string


def slide_lines(cue) -> list[list[str]]:
    """검증용: cue의 글상자마다 글자 줄 목록."""
    slide = slide_of(cue)
    return [rtf_plain_lines(e.element.text.rtf_data) for e in text_elements(slide)]
