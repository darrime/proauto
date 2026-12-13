"""Streamlit Community Cloud 앱이 잠들지 않게 깨웁니다.

Community Cloud 앱은 12시간 동안 방문이 없으면 잠듭니다. GitHub Actions
(`.github/workflows/keep-awake.yml`)가 몇 시간마다 이 스크립트를 실행해서
헤드리스 브라우저로 앱을 열고, 잠들어 있으면 "Yes, get this app back up!"
버튼을 누른 뒤 앱 화면이 뜰 때까지 기다립니다. 앱이 끝내 뜨지 않으면
실패(종료 코드 1)로 끝나서 GitHub가 실패 알림 메일을 보냅니다.

    pip install playwright
    python tools/keep_awake.py [URL] [--channel chrome] [--screenshot 화면.png]
"""
from __future__ import annotations

import argparse
import re
import sys
import time

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Frame, Page, sync_playwright

DEFAULT_URL = "https://proauto.streamlit.app/"
WAKE_BUTTON = re.compile(r"get this app back up", re.I)
# 앱 스크립트가 실제로 돌아서 화면 요소를 그렸을 때만 생기는 요소
APP_READY = '[data-testid="stElementContainer"], .element-container'


def _frames(page: Page):
    try:
        return list(page.frames)
    except PlaywrightError:
        return []


def click_wake_button(page: Page) -> bool:
    """잠든 화면의 깨우기 버튼이 보이면 누르고 True."""
    for frame in _frames(page):
        try:
            for button in (frame.get_by_role("button", name=WAKE_BUTTON), frame.get_by_text(WAKE_BUTTON)):
                if button.count() and button.first.is_visible():
                    button.first.click(timeout=10_000)
                    return True
        except PlaywrightError:
            continue  # 화면이 바뀌는 중
    return False


def ready_frame(page: Page) -> Frame | None:
    """앱 화면이 뜬 프레임 (없으면 None)."""
    for frame in _frames(page):
        try:
            if frame.locator(APP_READY).count():
                return frame
        except PlaywrightError:
            continue
    return None


def app_title(frame: Frame) -> str:
    try:
        heading = frame.locator("h1")
        if heading.count():
            return heading.first.inner_text(timeout=2000).strip()
    except PlaywrightError:
        pass
    return frame.url


def keep_awake(page: Page, url: str, timeout: float, stay: float, reload_every: float = 120,
               log=print) -> bool:
    page.goto(url, wait_until="domcontentloaded", timeout=90_000)
    deadline = time.monotonic() + timeout
    last_click = None
    last_action = time.monotonic()  # 마지막으로 페이지를 열거나 버튼을 누른 때
    while time.monotonic() < deadline:
        frame = ready_frame(page)
        if frame:
            # 접속을 잠깐 유지해서 방문 기록이 남게 함
            page.wait_for_timeout(stay * 1000)
            log(("앱이 깨어 있습니다" if last_click is None else "앱을 깨웠습니다") + f": {app_title(frame)}")
            return True
        if last_click is None or time.monotonic() - last_click > 60:
            if click_wake_button(page):
                last_click = last_action = time.monotonic()
                log("잠들어 있어서 깨우기 버튼을 눌렀습니다. 앱이 뜨길 기다립니다...")
        if time.monotonic() - last_action > reload_every:
            # main에 새 커밋이 올라가 앱이 다시 뜨는 중이면 새로고침해야 붙는 일이 있음
            log("앱이 아직 안 떠서 새로고침합니다.")
            try:
                page.reload(wait_until="domcontentloaded", timeout=90_000)
            except PlaywrightError as e:
                log(f"새로고침 실패: {e}")
            last_action = time.monotonic()
        page.wait_for_timeout(3000)
    log(f"{timeout:.0f}초 안에 앱 화면이 뜨지 않았습니다. 마지막 화면 글자:")
    for frame in _frames(page):
        try:
            text = " ".join(frame.locator("body").inner_text(timeout=2000).split())
        except PlaywrightError:
            continue
        log(f"  [{frame.url}] {text[:300] or '(빈 화면)'}")
    return False


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("url", nargs="?", default=DEFAULT_URL)
    ap.add_argument("--channel", help="설치된 브라우저 사용 (예: chrome)")
    ap.add_argument("--timeout", type=float, default=480, help="앱이 뜰 때까지 기다릴 초 (기본 480)")
    ap.add_argument("--reload-every", type=float, default=120, help="앱이 안 뜨면 새로고침할 간격(초, 기본 120)")
    ap.add_argument("--stay", type=float, default=20, help="앱이 뜬 뒤 머무를 초 (기본 20)")
    ap.add_argument("--screenshot", help="끝난 화면을 저장할 경로")
    args = ap.parse_args(argv)

    with sync_playwright() as p:
        browser = p.chromium.launch(channel=args.channel) if args.channel else p.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        try:
            ok = keep_awake(page, args.url, args.timeout, args.stay, args.reload_every)
        except PlaywrightError as e:
            print(f"앱을 열지 못했습니다: {e}")
            ok = False
        if args.screenshot:
            try:
                page.screenshot(path=args.screenshot, full_page=True)
            except PlaywrightError:
                pass
        browser.close()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
