"""만든 프레젠테이션을 파일로 저장합니다.

- "bundle": <이름>.probundle  (배경 이미지·하단 바 등 쓰인 미디어를 함께 넣음, 기본값)
- "pro":    <이름>.pro       (프로젝트 파일만. 미디어는 교회 컴퓨터에 이미 있다고 가정)
- "both":   둘 다
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from urllib.parse import unquote

from .build import BuildResult
from .bundle import Bundle, write_bundle

FORMATS = ("bundle", "pro", "both")


def safe_filename(name: str) -> str:
    name = unicodedata.normalize("NFC", name).strip()
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name)
    return name or "자막"


def referenced_urls(msg) -> set[str]:
    """메시지 안의 모든 absolute_string(파일 URL)."""
    out: set[str] = set()
    for f, v in msg.ListFields():
        if f.message_type is None:
            if f.name == "absolute_string" and isinstance(v, str):
                out.add(v)
            continue
        if f.message_type.GetOptions().map_entry:
            continue
        if f.is_repeated:
            for x in v:
                out |= referenced_urls(x)
        else:
            out |= referenced_urls(v)
    return out


def _url_to_arc(url: str) -> str | None:
    if not url.startswith("file://"):
        return None
    return unicodedata.normalize("NFC", unquote(url[len("file://"):]))


def collect_media(result: BuildResult, template_bundle: Bundle) -> dict[str, bytes]:
    wanted = {a for a in (_url_to_arc(u) for u in referenced_urls(result.presentation)) if a}
    media: dict[str, bytes] = {}
    for arc, blob in template_bundle.media.items():
        if arc in wanted or ("/" + arc.lstrip("/")) in wanted:
            media[arc] = blob
    for arc, blob in result.new_media.items():
        media[arc] = blob
    return media


def save_output(result: BuildResult, template_bundle: Bundle, out_dir: str | Path,
                name: str, fmt: str = "bundle") -> list[Path]:
    if fmt not in FORMATS:
        raise ValueError(f"저장 형식은 {', '.join(FORMATS)} 중 하나여야 합니다: {fmt!r}")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    base = safe_filename(name)
    pro_bytes = result.presentation.SerializeToString()
    written: list[Path] = []
    if fmt in ("bundle", "both"):
        b = Bundle(pro_name=base + ".pro", pro_bytes=pro_bytes, media=collect_media(result, template_bundle))
        p = out_dir / (base + ".probundle")
        write_bundle(p, b)
        written.append(p)
    if fmt in ("pro", "both"):
        p = out_dir / (base + ".pro")
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_bytes(pro_bytes)
        tmp.replace(p)
        written.append(p)
    return written
