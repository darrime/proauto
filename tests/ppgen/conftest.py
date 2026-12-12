"""ppgen 시험 공용 준비물.

견본 번들은 다음 순서로 고릅니다.
1. 환경 변수 PROAUTO_TEMPLATE가 가리키는 파일 (교회에서 내보낸 .probundle / .pro)
2. 저장소의 templates/ 폴더(공개 저장소에는 올라가지 않음)에 있는 첫 .probundle / .pro
3. 둘 다 없으면 ppgen.sample_template로 만든 합성 견본

그래서 공개 저장소만 받아도 시험이 모두 돌고, 교회 견본이 있으면 같은 시험을 그 견본으로 돌립니다.
교회 정답과 비교하는 시험은 test_church_key.py에 따로 있습니다.
"""
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "tests" / "fixtures"
THEME = ROOT / "extractor" / "theme.json"
TEMPLATES_DIR = ROOT / "templates"
TEMPLATE_EXTS = (".probundle", ".pro")
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def env_file(name: str) -> Path | None:
    """환경 변수가 있는 파일을 가리키면 그 경로, 아니면 None."""
    value = os.environ.get(name)
    if not value:
        return None
    p = Path(value).expanduser()
    return p if p.is_file() else None


def real_template_path() -> Path | None:
    env = env_file("PROAUTO_TEMPLATE")
    if env:
        return env
    if TEMPLATES_DIR.is_dir():
        for p in sorted(TEMPLATES_DIR.iterdir()):
            if p.is_file() and not p.name.startswith(".") and p.suffix.lower() in TEMPLATE_EXTS:
                return p
    return None


def load_bundle_file(path: Path):
    from ppgen.bundle import Bundle, read_bundle
    if path.suffix.lower() == ".pro":
        return Bundle(pro_name=path.name, pro_bytes=path.read_bytes(), media={})
    return read_bundle(path)


@pytest.fixture(scope="session")
def fixtures_dir() -> Path:
    return FIX


@pytest.fixture(scope="session")
def sample_bundle():
    """합성 견본 (늘 같은 내용 구성. UUID만 새로 만듦)."""
    from ppgen.sample_template import build_sample_bundle
    return build_sample_bundle()


@pytest.fixture(scope="session")
def template_path():
    """실제 견본 파일 경로, 합성 견본을 쓰면 None."""
    return real_template_path()


@pytest.fixture(scope="session")
def template_bundle(template_path, sample_bundle):
    if template_path is not None:
        return load_bundle_file(template_path)
    return sample_bundle


@pytest.fixture(scope="session")
def theme():
    return json.loads(THEME.read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def cfg(theme):
    from ppgen.config import load_config
    return load_config(theme)


@pytest.fixture(scope="session")
def template(template_bundle, cfg):
    from ppgen.template import load_template
    return load_template(template_bundle, cfg)


@pytest.fixture(scope="session")
def subs():
    return json.loads((FIX / "sample_subs.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def built(subs, template, theme, cfg):
    from ppgen.build import build_presentation
    return build_presentation(subs, template, theme, cfg)
