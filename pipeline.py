"""웹앱과 명령줄이 함께 쓰는 처리 흐름: 원고 PDF → 자막 데이터 → ProPresenter 파일.

파일은 모두 메모리(bytes)로 주고받고, 처리 중에만 임시 폴더를 씁니다. 처리가 끝나면 임시 폴더는 지워집니다.
"""
from __future__ import annotations

import copy
import json
import os
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EXTRACTOR = ROOT / "extractor"
TEMPLATES_DIR = ROOT / "templates"
REGISTERED_DIR = TEMPLATES_DIR / ".registered"   # 웹앱에서 등록한 예배별 견본 (비밀 설정이 없을 때)
TEMPLATE_EXTS = (".probundle", ".pro")

if str(EXTRACTOR) not in sys.path:
    sys.path.insert(0, str(EXTRACTOR))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import preview  # noqa: E402
import proauto  # noqa: E402

from ppgen.build import build_presentation, presentation_name  # noqa: E402
from ppgen.bundle import Bundle, read_template  # noqa: E402
from ppgen.config import load_config  # noqa: E402
from ppgen.save import save_output, safe_filename  # noqa: E402
from ppgen.template import load_template  # noqa: E402

KIND_LABEL = {"verse": "성경구절", "lower_third": "하단자막", "full_text": "통자막", "image": "이미지"}


def source_stamp() -> dict[str, int]:
    """웹앱이 불러 쓰는 파이썬 파일(app.py 제외)과 수정 시각."""
    files = [*ROOT.glob("*.py"), *EXTRACTOR.glob("*.py"), *(ROOT / "ppgen").glob("*.py")]
    return {str(f): f.stat().st_mtime_ns for f in files if f.name != "app.py"}


# 이 모듈을 읽은 때의 파일 수정 시각. app.py가 지금 파일과 비교해 바뀌었으면 모듈을 다시 읽습니다.
SOURCE_STAMP = source_stamp()

# 원고 종류(모드) → 화면 이름. 모드마다 분류 규칙(config)과 자막 규격(theme)이 다릅니다.
MODES = {"default": "다윗공동체", "adult": "성인예배"}
_CONFIG_FILES = {"default": "config.json", "adult": "config_adult.json"}


# ---------------------------------------------------------------- 설정
def _mode(mode: str | None) -> str:
    mode = mode or "default"
    if mode not in MODES:
        raise ValueError(f"알 수 없는 모드: {mode} ({', '.join(MODES)} 중 하나)")
    return mode


def config_path(mode: str | None = "default") -> Path:
    return EXTRACTOR / _CONFIG_FILES[_mode(mode)]


def load_settings(mode: str | None = "default") -> tuple[dict, dict]:
    """(분류 규칙 config, 테마 theme). theme은 config["theme"]에도 들어 있습니다."""
    cfg = proauto.load_config(str(config_path(mode)))
    return cfg, cfg["theme"]


def doc_mode(doc: dict) -> str:
    """자막 데이터에 적힌 모드 (없으면 기본)."""
    m = ((doc or {}).get("meta") or {}).get("mode")
    return m if m in MODES else "default"


# ---------------------------------------------------------------- A/B: 자막 추출
@dataclass
class Extracted:
    doc: dict
    preview_html: str
    json_name: str
    html_name: str

    @property
    def json_bytes(self) -> bytes:
        return json.dumps(self.doc, ensure_ascii=False, indent=1).encode("utf-8")


def extract_pdf(pdf_bytes: bytes, filename: str, passage_text: str | None = None,
                mode: str | None = "default") -> Extracted:
    """원고 PDF 내용 → 자막 데이터와 미리보기 HTML. mode: "default"(기본) / "adult"(성인예배)."""
    mode = _mode(mode)
    base = Path(filename).stem or "원고"
    with tempfile.TemporaryDirectory(prefix="proauto-") as tmp:
        pdf_path = Path(tmp) / (safe_filename(base) + ".pdf")
        pdf_path.write_bytes(pdf_bytes)
        passage_path = None
        if passage_text and passage_text.strip():
            passage_path = Path(tmp) / "passage.txt"
            passage_path.write_text(passage_text, encoding="utf-8")
        doc, _jp, hp = proauto.run(str(pdf_path), out_dir=tmp,
                                   config_path=str(config_path(mode)),
                                   passage_path=str(passage_path) if passage_path else None)
        html = Path(hp).read_text(encoding="utf-8")
    doc["meta"]["source_file"] = filename
    doc["meta"].setdefault("mode", mode)
    return Extracted(doc=doc, preview_html=html, json_name=f"{base}.자막.json",
                     html_name=f"{base}.미리보기.html")


def sample_pdf_bytes(mode: str | None = "default") -> bytes:
    """표시가 들어간 가짜 원고 PDF (시험용). 성인예배 모드는 성인예배 원고 모양의 견본."""
    if _mode(mode) == "adult":
        from sample_pdf import make_adult_sample_pdf
        return make_adult_sample_pdf()
    from sample_pdf import make_sample_pdf
    return make_sample_pdf()


def from_json(json_bytes: bytes, filename: str, mode: str | None = None) -> Extracted:
    """이미 만든(또는 고친) ~.자막.json을 그대로 씁니다. 모드는 자막 데이터에 적힌 것, 없으면 mode."""
    doc = json.loads(json_bytes.decode("utf-8-sig"))
    if doc.get("schema") != "proauto.subtitles/v1":
        raise ValueError("자막 데이터 형식이 아닙니다 (schema가 proauto.subtitles/v1이어야 함)")
    has_mode = ((doc.get("meta") or {}).get("mode")) in MODES
    _cfg, theme = load_settings(doc_mode(doc) if has_mode else mode)
    base = Path(filename).name
    for suffix in (".json", ".자막"):
        if base.endswith(suffix):
            base = base[: -len(suffix)]
    return Extracted(doc=doc, preview_html=preview.render(doc, theme), json_name=f"{base}.자막.json",
                     html_name=f"{base}.미리보기.html")


# ---------------------------------------------------------------- 견본
@dataclass
class TemplateSource:
    bundle: Bundle
    label: str          # 화면에 보여줄 설명
    is_sample: bool = False


def local_templates() -> list[Path]:
    """templates/ 폴더(깃에 올라가지 않음)에 둔 견본 파일들."""
    if not TEMPLATES_DIR.is_dir():
        return []
    return sorted(p for p in TEMPLATES_DIR.iterdir() if p.suffix.lower() in TEMPLATE_EXTS and p.is_file())


def template_from_bytes(data: bytes, filename: str) -> TemplateSource:
    return TemplateSource(read_template(data, filename), filename)


def template_from_path(path: Path) -> TemplateSource:
    return TemplateSource(read_template(path.read_bytes(), path.name), f"templates/{path.name}")


def check_template(data: bytes, filename: str, mode: str | None = "default",
                   looks: dict | None = None) -> TemplateSource:
    """견본으로 쓸 수 있는지 확인합니다: 번들을 읽고 모드 규격으로 유형별 견본 슬라이드를 찾습니다. 안 되면 예외."""
    src = template_from_bytes(data, filename)
    _cfg, theme = load_settings(mode)
    theme = copy.deepcopy(theme)
    if looks:
        theme.setdefault("propresenter", {})["looks"] = {k: v for k, v in looks.items() if v}
    load_template(src.bundle, load_config(theme))
    return src


def sample_template(looks: dict | None = None) -> TemplateSource:
    from ppgen.sample_template import build_sample_bundle
    looks = looks or {}
    b = build_sample_bundle(lower_third_look=looks.get("lower_third"), fullscreen_look=looks.get("fullscreen"))
    return TemplateSource(b, "샘플 견본 (시험용)", is_sample=True)


# ---------------------------------------------------------------- C: ProPresenter 파일 만들기
@dataclass
class Built:
    files: list[tuple[str, bytes]] = field(default_factory=list)   # (파일 이름, 내용)
    slides: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    name: str = ""

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for s in self.slides:
            out[s["kind"]] = out.get(s["kind"], 0) + 1
        return out


def build_files(doc: dict, template: TemplateSource, *, fmt: str = "bundle", name: str = "",
                looks: dict | None = None, images: dict[str, bytes] | None = None,
                image_placeholder: bool = False, mode: str | None = None) -> Built:
    """자막 데이터 + 견본 → .probundle / .pro 파일 내용. mode가 없으면 자막 데이터에 적힌 모드."""
    _cfg, theme = load_settings(mode or doc_mode(doc))
    theme = copy.deepcopy(theme)
    pp = theme.setdefault("propresenter", {})
    if looks:
        pp["looks"] = {k: v for k, v in looks.items() if v}
    if name:
        pp["presentation_name"] = name
    pp["image_placeholder"] = bool(image_placeholder)
    cfg = load_config(theme)

    tpl = load_template(template.bundle, cfg)
    warnings: list[str] = []
    if fmt in ("bundle", "both") and not template.bundle.media:
        warnings.append("견본이 .pro 파일이라 배경 이미지가 없습니다. .pro 파일만 만들었습니다 "
                        "(배경 이미지가 이미 있는 교회 컴퓨터에서 쓰세요).")
        fmt = "pro"

    with tempfile.TemporaryDirectory(prefix="proauto-") as tmp:
        images_dir = None
        if images:
            images_dir = Path(tmp) / "images"
            images_dir.mkdir()
            for fname, blob in images.items():
                (images_dir / os.path.basename(fname)).write_bytes(blob)
        result = build_presentation(doc, tpl, theme, cfg, images_dir=images_dir)
        out_name = presentation_name(tpl, cfg)
        out_dir = Path(tmp) / "out"
        paths = save_output(result, template.bundle, out_dir, out_name, fmt)
        files = [(p.name, p.read_bytes()) for p in paths]
    return Built(files=files, slides=result.slides, warnings=warnings + result.warnings, name=out_name)
