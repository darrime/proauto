"""설정: theme.json의 "propresenter" 블록을 읽고, 빠진 값은 기본값으로 채웁니다."""
from __future__ import annotations

import copy
import json
from pathlib import Path

DEFAULTS: dict = {
    # 견본으로 쓸 교회 번들 (지난주 번들이면 충분). 비우면 templates/ 폴더의 첫 .probundle/.pro
    "template": "",
    # 만들어질 프레젠테이션 이름 (교회 재생목록에 걸린 이름과 같게). 비우면 견본 프레젠테이션 이름
    "presentation_name": "",
    # 청중 외형 이름: 견본 슬라이드에 붙은 외형으로 유형을 구분
    "looks": {"lower_third": "하단광고", "fullscreen": "통자막"},
    # 저장 형식: "bundle"(.probundle, 배경 이미지 포함) | "pro"(.pro만) | "both"
    "save_format": "bundle",
    "output_dir": "출력",
    # 공유폴더 (예: Mac "/Volumes/공유/자막/설교본문파일"). 비우면 전달 안 함
    "share_dir": "",
    # ProPresenter 네트워크 API (설정 → 네트워크)
    "api": {"host": "127.0.0.1", "port": 50001, "timeout": 5},
    # 성경구절 빈 줄 (B단계 결과에 blank_before가 있으면 그것을 따름):
    # "non_consecutive"(이어지지 않는 절 사이만) | "always" | "never"
    "verse_blank_line": "non_consecutive",
    # 성경구절 내려쓰기에 쓰는 공백
    "continuation_indent": "    ",
    # 이미지 파일이 없을 때 "그림1 넣을 자리" 슬라이드를 만들지 (기본: 만들지 않고 경고만)
    "image_placeholder": False,
    # 이미지 파일을 찾을 폴더 (그림1.jpg, 그림2.png …). 비우면 원고 옆 "이미지" 폴더
    "images_dir": "",
    # 대지별로 슬라이드 그룹을 나눌지 (교회 파일은 나누지 않음)
    "group_by_section": False,
    # 강조색: theme.colors.emphasis가 있으면 그 값을 씀
    "emphasis_fallback": "#800040",
}


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load_theme(theme_path: str | Path | None) -> dict:
    if not theme_path:
        return {}
    return json.loads(Path(theme_path).read_text(encoding="utf-8"))


def load_config(theme: dict | None) -> dict:
    """theme(dict)의 "propresenter" 블록 + 기본값."""
    return _merge(DEFAULTS, (theme or {}).get("propresenter", {}))


def emphasis_hex(theme: dict | None, cfg: dict) -> str:
    return ((theme or {}).get("colors") or {}).get("emphasis") or cfg["emphasis_fallback"]
