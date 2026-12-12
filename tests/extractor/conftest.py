"""extractor 시험 공통 준비: 견본 원고 PDF를 만들어 proauto.run으로 한 번 돌려 둔다.

실제 설교 원고는 쓰지 않는다. extractor/sample_pdf.py가 지어낸 원고만 쓴다.
"""
import sys
from pathlib import Path

import pytest

EXTRACTOR = Path(__file__).resolve().parents[2] / "extractor"
if str(EXTRACTOR) not in sys.path:
    sys.path.insert(0, str(EXTRACTOR))   # extractor 모듈들은 서로를 이름만으로 import 한다

import proauto  # noqa: E402
import sample_pdf  # noqa: E402


@pytest.fixture(scope="session")
def extractor_dir() -> Path:
    return EXTRACTOR


@pytest.fixture(scope="session")
def proauto_cfg():
    return proauto.load_config()


@pytest.fixture(scope="session", params=["rect", "line"])
def underline_style(request):
    """밑줄 모양: rect = 얇게 칠한 사각형, line = 선 (내보내는 프로그램에 따라 둘 다 나온다)."""
    return request.param


@pytest.fixture(scope="session")
def sample_pdf_path(tmp_path_factory, underline_style) -> Path:
    path = tmp_path_factory.mktemp(f"sample_{underline_style}") / "sample_sermon.pdf"
    path.write_bytes(sample_pdf.make_sample_pdf(underline_style))
    return path


@pytest.fixture(scope="session")
def extracted(sample_pdf_path):
    doc, json_path, html_path = proauto.run(str(sample_pdf_path), str(sample_pdf_path.parent / "out"))
    return {"doc": doc, "json_path": Path(json_path), "html_path": Path(html_path)}


@pytest.fixture(scope="session")
def doc(extracted):
    return extracted["doc"]
