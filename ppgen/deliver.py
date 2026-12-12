"""D1·D3: 만든 번들을 ProPresenter로 열고, 공유폴더로 보냅니다."""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

BACKUP_DIRNAME = "_백업"


class DeliverError(Exception):
    """공유폴더 전달 실패 (한국어 메시지)."""


class OpenError(Exception):
    """ProPresenter로 열기 실패 (한국어 메시지)."""


@dataclass(frozen=True)
class DeliverResult:
    dest: Path
    backup: Path | None


def _backup_path(dest_dir: Path, existing: Path, now: datetime) -> Path:
    folder = dest_dir / BACKUP_DIRNAME
    base = f"{existing.stem}_{now:%y%m%d-%H%M%S}"
    cand = folder / f"{base}{existing.suffix}"
    n = 2
    while cand.exists():
        cand = folder / f"{base}-{n}{existing.suffix}"
        n += 1
    return cand


def deliver(file: str | Path, dest_dir: str | Path, backup: bool = True,
            now: datetime | None = None) -> DeliverResult:
    """file을 dest_dir(공유폴더)에 복사합니다.

    같은 이름 파일이 이미 있으면, backup=True일 때 dest_dir/_백업/<이름>_<YYMMDD-HHMMSS><확장자>로
    먼저 옮긴 뒤 새 파일을 넣습니다. 원본 file은 그대로 남습니다.
    """
    src = Path(file)
    dest_dir = Path(dest_dir)
    if not src.is_file():
        raise DeliverError(f"보낼 파일이 없습니다: {src}")
    if not dest_dir.is_dir():
        raise DeliverError(
            f"공유폴더를 찾을 수 없습니다: {dest_dir}\n"
            "공유폴더가 연결돼 있는지 확인하세요 (Finder에서 공유 서버에 접속했는지, 경로가 맞는지). "
            "번들은 출력 폴더에 그대로 저장돼 있습니다."
        )
    dest = dest_dir / src.name
    now = now or datetime.now()
    backup_to: Path | None = None
    try:
        # 먼저 같은 폴더에 임시 파일로 복사한 뒤 바꿔치기: 복사 도중 끊겨도 기존 파일이 깨지지 않음
        fd, tmp_name = tempfile.mkstemp(prefix=".ppgen-", suffix=src.suffix, dir=dest_dir)
        os.close(fd)
        tmp = Path(tmp_name)
        try:
            shutil.copyfile(src, tmp)
            if dest.exists() and backup:
                backup_to = _backup_path(dest_dir, dest, now)
                backup_to.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(dest), str(backup_to))
            os.replace(tmp, dest)
        finally:
            if tmp.exists():
                tmp.unlink()
    except OSError as e:
        raise DeliverError(
            f"공유폴더에 파일을 쓸 수 없습니다: {dest_dir} ({e.strerror or e})\n"
            "공유폴더가 연결돼 있는지, 쓰기 권한(방문자 접속 등)이 있는지 확인하세요."
        ) from e
    return DeliverResult(dest=dest, backup=backup_to)


def open_in_propresenter(file: str | Path, *, system: str | None = None,
                         runner: Callable[[list[str]], object] | None = None,
                         startfile: Callable[[str], object] | None = None) -> None:
    """번들(.probundle)이나 .pro 파일을 ProPresenter로 엽니다 (가져오기 창이 뜹니다).

    macOS: `open -a ProPresenter <파일>`, Windows: 연결 프로그램으로 열기.
    system/runner/startfile은 테스트용입니다.
    """
    f = Path(file)
    if not f.is_file():
        raise OpenError(f"열 파일이 없습니다: {f}")
    system = system or platform.system()
    if system == "Darwin":
        run = runner or (lambda args: subprocess.run(args, check=True, capture_output=True))
        try:
            run(["open", "-a", "ProPresenter", str(f)])
        except (OSError, subprocess.CalledProcessError) as e:
            raise OpenError(
                "ProPresenter로 열지 못했습니다. ProPresenter가 설치돼 있는지 확인하고, "
                f"직접 파일 → 가져오기로 넣어 주세요. ({e})"
            ) from e
        return
    if system == "Windows":
        start = startfile or getattr(os, "startfile", None)
        if start is None:
            raise OpenError("이 Python에서는 파일을 열 수 없습니다. ProPresenter에서 파일 → 가져오기로 넣어 주세요.")
        try:
            start(str(f))
        except OSError as e:
            raise OpenError(
                "ProPresenter로 열지 못했습니다. .probundle 파일이 ProPresenter에 연결돼 있지 않을 수 있습니다. "
                f"ProPresenter에서 파일 → 가져오기로 넣어 주세요. ({e})"
            ) from e
        return
    raise OpenError(
        f"이 컴퓨터({system})에서는 ProPresenter로 자동으로 열 수 없습니다. "
        "ProPresenter에서 파일 → 가져오기로 넣어 주세요."
    )
