from pathlib import Path

import cv2
import numpy as np
import pytest

from detector import Detector, Hit, Rect
from scanner import ADVANCE_TIMEOUT, WEB_RETRY_LIMIT, Scanner

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> np.ndarray:
    return cv2.cvtColor(cv2.imread(str(FIXTURES / name)), cv2.COLOR_BGR2RGB)


@pytest.fixture(scope="module")
def detector() -> Detector:
    return Detector()


@pytest.mark.parametrize(
    "image, button, point",
    [
        ("vortex_download_mod_dialog.png", "vortex", (375, 430)),
        ("vortex_download_mod_dialog_focused.png", "vortex", (375, 429)),
        ("vortex_download_mod_dialog_hover.png", "vortex", (375, 429)),
        ("nexus_slow_download_page.png", "website", (211, 369)),
        ("vortex_download_mod_dialog.png", "website", None),
        ("nexus_slow_download_page.png", "vortex", None),
        ("download_starting.png", "starting", (304, 41)),
        ("nexus_slow_download_page.png", "starting", None),
        ("vortex_download_mod_dialog.png", "starting", None),
    ],
)
def test_detector_on_real_screenshots(detector, image, button, point):
    hit = detector.find(load(image), button)
    if point is None:
        assert hit is None
    else:
        assert hit is not None
        assert abs(hit.x - point[0]) <= 15 and abs(hit.y - point[1]) <= 15


class FakeScreen:
    def __init__(self) -> None:
        self.img = np.zeros((600, 800, 3), np.uint8)
        self.clicks: list[tuple[int, int]] = []
        self.scrolls = 0

    def capture(self):
        return self.img.copy()

    def vortex_window(self):
        return Rect(0, 0, 800, 600)

    def screen_x(self, x):
        return x

    def browser_window(self):
        return None

    def scroll_browser(self):
        self.scrolls += 1
        return True

    def click(self, x, y):
        self.clicks.append((x, y))
        return True


class FakeFinder:
    def __init__(self) -> None:
        self.visible: set[str] = set()

    def find(self, img, button, region=None):
        return Hit(400, 500, 20) if button in self.visible else None


class Clock:
    t = 0.0

    def __call__(self):
        return self.t


def make():
    screen, finder, clock = FakeScreen(), FakeFinder(), Clock()
    return screen, finder, clock, Scanner(screen, finder, clock=clock, sleep=lambda s: None)


def test_vortex_then_website_then_next_mod():
    screen, finder, clock, s = make()
    finder.visible = {"vortex", "website"}
    s.step()
    assert s.state == "website"
    s.step()
    assert s.state == "vortex" and s.clicks == 2
    # same mod still showing: no duplicate click
    s.step()
    assert s.clicks == 2
    # next mod appears (dialog content changes) -> click
    screen.img[100:300, 200:600] = 255
    s.step()
    assert s.clicks == 3


def test_retries_same_mod_after_timeout():
    screen, finder, clock, s = make()
    finder.visible = {"vortex", "website"}
    s.step(); s.step()
    clock.t = ADVANCE_TIMEOUT + 1
    s.step()
    assert s.clicks == 3


def test_missing_website_button_scrolls_then_returns_to_vortex():
    screen, finder, _, s = make()
    finder.visible = {"vortex"}
    s.step()
    for _ in range(WEB_RETRY_LIMIT):
        s.step()
        assert s.state == "website"
    assert screen.scrolls == WEB_RETRY_LIMIT
    s.step()
    assert s.state == "vortex"


def test_download_already_starting_returns_to_vortex_without_scrolling():
    screen, finder, _, s = make()
    finder.visible = {"vortex"}
    s.step()
    finder.visible = {"vortex", "starting"}
    s.step()
    assert s.state == "vortex" and screen.scrolls == 0 and s.clicks == 1
    # and the duplicate-tab guard is on: same mod showing -> no new click
    s.step()
    assert s.clicks == 1
