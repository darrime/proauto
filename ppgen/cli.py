"""명령줄: python -m ppgen <명령> ...

  make     원고 PDF 또는 자막 JSON(A/B 결과) → ProPresenter 번들/프로젝트 파일
  review   ProPresenter에 가져온 뒤, API 썸네일로 검수 화면 만들기
  deliver  만든 번들을 공유폴더에 복사 (같은 이름이 있으면 _백업 폴더로 옮김)
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from .config import load_config, load_theme

HERE = Path(__file__).resolve().parent.parent  # 레포 최상위 폴더


def _say(msg: str = "") -> None:
    print(msg, flush=True)


def _find_theme(arg: str | None, subs_path: Path | None) -> Path | None:
    """theme.json 찾기: --theme > 최상위 theme.json > extractor/theme.json > 자막 JSON 옆."""
    if arg:
        return Path(arg)
    cands = [HERE / "theme.json", HERE / "extractor" / "theme.json"]
    if subs_path:
        cands += [subs_path.parent / "theme.json", subs_path.parent.parent / "theme.json"]
    return next((c for c in cands if c.is_file()), None)


def _resolve(p: str, base: Path) -> Path:
    q = Path(p).expanduser()
    return q if q.is_absolute() else (base / q)


def _find_template(cfg: dict) -> Path | None:
    """견본: 설정의 template > templates/ 폴더의 첫 .probundle/.pro."""
    if cfg.get("template"):
        return _resolve(cfg["template"], HERE)
    folder = HERE / "templates"
    if folder.is_dir():
        found = sorted(p for p in folder.iterdir() if p.suffix.lower() in (".probundle", ".pro"))
        if found:
            return found[0]
    return None


def _subs_from_pdf(pdf: Path, out_dir: Path) -> Path:
    """원고 PDF면 자막 추출(A/B)을 먼저 돌려 ~.자막.json을 만듭니다."""
    sys.path.insert(0, str(HERE / "extractor"))
    import proauto  # type: ignore
    _doc, json_path, html_path = proauto.run(str(pdf), out_dir=str(out_dir))
    _say(f"자막 추출: {json_path}")
    _say(f"미리보기: {html_path}")
    return Path(json_path)


def _report_path(out_dir: Path, name: str) -> Path:
    from .save import safe_filename
    return out_dir / f"{safe_filename(name)}.생성기록.json"


# ------------------------------------------------------------------ make
def cmd_make(a: argparse.Namespace) -> int:
    from .build import build_presentation, presentation_name
    from .bundle import read_template
    from .save import FORMATS, save_output
    from .template import load_template

    subs_path = Path(a.subs)
    if subs_path.suffix.lower() == ".pdf":
        subs_path = _subs_from_pdf(subs_path, subs_path.parent)
    subs = json.loads(subs_path.read_text(encoding="utf-8"))
    theme_path = _find_theme(a.theme, subs_path)
    theme = load_theme(theme_path)
    cfg = load_config(theme)
    base = theme_path.parent if theme_path else HERE

    fmt = a.format or cfg["save_format"]
    if fmt not in FORMATS:
        _say(f"저장 형식은 {', '.join(FORMATS)} 중 하나여야 합니다: {fmt}")
        return 2
    if a.name:
        cfg["presentation_name"] = a.name
    tpl_path = Path(a.template) if a.template else _find_template(cfg)
    if not tpl_path or not tpl_path.is_file():
        _say(f"견본 번들을 찾지 못했습니다: {tpl_path or '(없음)'}\n"
             "교회에서 내보낸 번들(.probundle)을 'templates' 폴더에 넣거나 --template로 지정하세요.")
        return 2
    out_dir = Path(a.out) if a.out else _resolve(cfg["output_dir"], HERE)
    images_dir = (Path(a.images) if a.images else
                  (_resolve(cfg["images_dir"], base) if cfg.get("images_dir") else subs_path.parent / "이미지"))

    _say(f"자막: {subs_path.name}")
    _say(f"테마: {theme_path or '(기본값)'}")
    _say(f"견본: {tpl_path.name}")
    bundle = read_template(tpl_path.read_bytes(), tpl_path.name)
    template = load_template(bundle, cfg)
    name = presentation_name(template, cfg)
    if fmt in ("bundle", "both") and not bundle.media:
        _say("견본이 .pro 파일이라 배경 이미지가 없어서 .pro만 만듭니다.")
        fmt = "pro"
    result = build_presentation(subs, template, theme, cfg, images_dir=images_dir)
    paths = save_output(result, bundle, out_dir, name, fmt)

    counts: dict[str, int] = {}
    for s in result.slides:
        counts[s["kind"]] = counts.get(s["kind"], 0) + 1
    label = {"verse": "성경구절", "lower_third": "하단자막", "full_text": "통자막", "image": "이미지"}
    _say("")
    _say(f"슬라이드 {len(result.slides)}장 만듦: " + ", ".join(f"{label.get(k, k)} {v}" for k, v in counts.items()))
    for p in paths:
        _say(f"저장: {p}")
    if result.warnings:
        _say("")
        _say("확인할 것:")
        for w in result.warnings:
            _say(f"  - {w}")

    report = {
        "made_at": datetime.now().isoformat(timespec="seconds"),
        "subs": str(subs_path.resolve()),
        "presentation_name": name,
        "files": [str(p) for p in paths],
        "slides": result.slides,
        "warnings": result.warnings,
    }
    _report_path(out_dir, name).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")

    bundle_path = next((p for p in paths if p.suffix == ".probundle"), paths[0])
    if a.open:
        from .deliver import OpenError, open_in_propresenter
        try:
            open_in_propresenter(bundle_path)
            _say("")
            _say("ProPresenter에서 가져오기 창이 뜨면 라이브러리를 고르고 가져오기를 누르세요.")
            _say("다 가져온 뒤 검수 화면을 만들려면: python -m ppgen review " + f'"{subs_path}"')
        except OpenError as e:
            _say(f"ProPresenter로 열지 못했습니다: {e}")
    if a.deliver:
        return _deliver(bundle_path, a.share_dir or cfg["share_dir"])
    return 0


# ------------------------------------------------------------------ deliver
def _deliver(file: Path, share_dir: str) -> int:
    from .deliver import DeliverError, deliver
    if not share_dir:
        _say("공유폴더가 설정돼 있지 않습니다. theme.json의 propresenter.share_dir 또는 --share-dir로 지정하세요.")
        return 2
    try:
        r = deliver(file, share_dir)
    except DeliverError as e:
        _say(str(e))
        _say(f"번들은 그대로 남아 있습니다: {file}")
        return 1
    _say(f"공유폴더에 넣음: {r.dest}")
    if r.backup:
        _say(f"기존 파일은 백업함: {r.backup}")
    return 0


def cmd_deliver(a: argparse.Namespace) -> int:
    theme = load_theme(_find_theme(a.theme, None))
    cfg = load_config(theme)
    return _deliver(Path(a.file), a.share_dir or cfg["share_dir"])


# ------------------------------------------------------------------ review
def cmd_review(a: argparse.Namespace) -> int:
    from .ppapi import APIError, ProPresenterAPI, find_api
    from .review import build_review_html, rows_from_build

    subs_path = Path(a.subs)
    subs = json.loads(subs_path.read_text(encoding="utf-8"))
    theme = load_theme(_find_theme(a.theme, subs_path))
    cfg = load_config(theme)
    out_dir = Path(a.out) if a.out else _resolve(cfg["output_dir"], HERE)
    name = a.name or cfg["presentation_name"]
    if not name:  # 이름을 안 정했으면 가장 최근 생성 기록
        recent = sorted(out_dir.glob("*.생성기록.json"), key=lambda p: p.stat().st_mtime)
        name = recent[-1].name[: -len(".생성기록.json")] if recent else ""
    rep_path = _report_path(out_dir, name)
    if not rep_path.is_file():
        _say(f"생성 기록이 없습니다: {rep_path}\n먼저 make로 번들을 만드세요.")
        return 2
    report = json.loads(rep_path.read_text(encoding="utf-8"))
    built = report["slides"]

    api_cfg = cfg["api"]
    port = a.port or api_cfg.get("port")
    api = ProPresenterAPI(api_cfg.get("host", "127.0.0.1"), port, api_cfg.get("timeout", 5))
    thumbs: list = []
    pp_info: dict = {"presentation": name}
    try:
        try:
            ver = api.version()
        except APIError:
            found = find_api(api_cfg.get("host", "127.0.0.1"))
            if not found:
                raise
            api = found
            ver = api.version()
        pp_info["version"] = ver.get("name") or ver.get("host_description") or str(ver)
        pres = api.find_presentation(name)
        if not pres:
            _say(f"ProPresenter 라이브러리에서 '{name}'을(를) 찾지 못했습니다. 가져오기를 마쳤는지 확인하세요.")
        else:
            pp_info["library"] = pres.get("library")
            n = api.slide_count(pres["uuid"])
            if n != len(built):
                _say(f"주의: ProPresenter 슬라이드 {n}장, 만든 슬라이드 {len(built)}장")
            thumbs = api.thumbnails(pres["uuid"], count=max(n, len(built)))
    except APIError as e:
        _say(f"ProPresenter API에 연결하지 못했습니다: {e}")
        _say("썸네일 없이 글자만으로 검수 화면을 만듭니다.")

    out = out_dir / f"{Path(rep_path.name).stem.replace('.생성기록', '')}.검수.html"
    build_review_html(subs, [s["text"] for s in built], thumbs, out, pp_info=pp_info,
                      rows=rows_from_build(subs, built))
    _say(f"검수 화면: {out}")
    return 0


# ------------------------------------------------------------------ main
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m ppgen", description="ProPresenter 자막 번들 생성기")
    sub = ap.add_subparsers(dest="cmd", required=True)

    m = sub.add_parser("make", help="자막 JSON으로 번들/프로젝트 파일 만들기")
    m.add_argument("subs", help="원고 PDF 또는 A/B단계 결과 (…자막.json)")
    m.add_argument("--theme", help="theme.json 경로")
    m.add_argument("--template", help="견본 번들(.probundle 또는 .pro) 경로 (기본: templates 폴더)")
    m.add_argument("--format", choices=["bundle", "pro", "both"],
                   help="저장 형식: bundle(.probundle, 기본) | pro(.pro만) | both")
    m.add_argument("--name", help="프레젠테이션 이름 (기본: 견본과 같은 이름)")
    m.add_argument("--out", help="저장 폴더 (기본: 출력)")
    m.add_argument("--images", help="이미지 폴더 (그림1.jpg …)")
    m.add_argument("--open", action="store_true", help="만든 뒤 ProPresenter로 열기")
    m.add_argument("--deliver", action="store_true", help="만든 뒤 공유폴더에 복사")
    m.add_argument("--share-dir", help="공유폴더 경로")
    m.set_defaults(func=cmd_make)

    r = sub.add_parser("review", help="ProPresenter 썸네일로 검수 화면 만들기")
    r.add_argument("subs")
    r.add_argument("--theme")
    r.add_argument("--name")
    r.add_argument("--out")
    r.add_argument("--port", type=int, help="ProPresenter 네트워크 포트")
    r.set_defaults(func=cmd_review)

    d = sub.add_parser("deliver", help="번들을 공유폴더에 복사")
    d.add_argument("file")
    d.add_argument("--theme")
    d.add_argument("--share-dir")
    d.set_defaults(func=cmd_deliver)

    a = ap.parse_args(argv)
    try:
        return a.func(a)
    except Exception as e:  # 사용자에게는 한 줄로
        if getattr(a, "debug", False):
            raise
        _say(f"오류: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
