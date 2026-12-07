"""The download loop: click Vortex's "Download manually", then the website's
"Slow download", then back to Vortex for the next mod.
"""

from __future__ import annotations

import logging
import time
from typing import Callable, Optional, Protocol

import cv2
import numpy as np

from detector import Hit, Rect

log = logging.getLogger(__name__)

WEB_RETRY_LIMIT = 5  # website passes without a button before rechecking Vortex
# (each miss scrolls the page down; a half-width page hides the button below the fold)
# Vortex keeps showing the same mod until its download starts; clicking
# "Download manually" again before then opens a duplicate browser tab.
ADVANCE_TIMEOUT = 30.0  # seconds to wait for the next mod before retrying
SIGNATURE_GAP = 40  # px above the button left out (hover highlight)
SIDE_MARGIN = 0.2  # share of window width left out each side (browser overlap)
PIXEL_DELTA = 25  # grayscale difference that counts as a changed pixel
CHANGED_FRACTION = 0.005  # changed-pixel share that means a new mod


class Screen(Protocol):
    def capture(self) -> np.ndarray: ...
    def vortex_window(self) -> Optional[Rect]: ...
    def screen_x(self, img_x: int) -> int: ...
    def click(self, x: int, y: int) -> bool: ...
    def scroll_browser(self) -> bool: ...
    def browser_window(self) -> Optional[Rect]: ...


class Finder(Protocol):
    def find(self, img: np.ndarray, button: str, region: Optional[Rect] = None) -> Optional[Hit]: ...


def dialog_signature(img: np.ndarray, win: Rect, button_y: int) -> np.ndarray:
    """Grayscale crop of the Vortex dialog's mod card, above the button."""
    margin = int((win.x2 - win.x1) * SIDE_MARGIN)
    x1, x2 = max(0, win.x1 + margin), min(img.shape[1], win.x2 - margin)
    y1, y2 = max(0, win.y1), max(0, min(img.shape[0], button_y - SIGNATURE_GAP))
    return cv2.cvtColor(img[y1:y2, x1:x2], cv2.COLOR_RGB2GRAY)


def dialog_changed(before: np.ndarray, after: np.ndarray) -> bool:
    """True if two signatures show different content (compared top-left aligned)."""
    h, w = min(before.shape[0], after.shape[0]), min(before.shape[1], after.shape[1])
    if h == 0 or w == 0:
        return True
    diff = cv2.absdiff(before[:h, :w], after[:h, :w]) > PIXEL_DELTA
    return np.count_nonzero(diff) / diff.size > CHANGED_FRACTION


def search_region(win: Rect, screen_left: int) -> Rect:
    """Middle of the Vortex window, where its download dialog sits."""
    pad = 1 / (5 + (5 - screen_left / 512))
    dw, dh = int((win.x2 - win.x1) * pad), int((win.y2 - win.y1) * pad)
    return Rect(win.x1 + dw, win.y1 + dh, win.x2 - dw, win.y2 - dh)


class Scanner:
    """Call `step()` once per pass; `clicks` counts successful clicks."""

    def __init__(
        self,
        screen: Screen,
        finder: Finder,
        click_delay: float = 2.0,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._screen, self._finder = screen, finder
        self._click_delay, self._clock, self._sleep = click_delay, clock, sleep
        self.state = "vortex"
        self.clicks = 0
        self._web_misses = 0
        self._clicked_sig: Optional[np.ndarray] = None
        self._advance_guard: Optional[tuple[np.ndarray, float]] = None
        self._last_status = ""

    def run(self) -> None:
        while True:
            self.step()
            self._sleep(self._click_delay)

    def step(self) -> None:
        img = self._screen.capture()
        if self.state == "vortex":
            self._vortex(img)
        else:
            self._website(img)

    def _status(self, text: str) -> None:
        if text != self._last_status:
            log.info(text)
            self._last_status = text

    def _click(self, hit: Hit) -> bool:
        if not self._screen.click(hit.x, hit.y):
            return False
        self.clicks += 1
        return True

    def _vortex(self, img: np.ndarray) -> None:
        win = self._screen.vortex_window()
        if win is None:
            self._status("Waiting for Vortex window...")
            return
        hit = self._finder.find(img, "vortex", search_region(win, self._screen.screen_x(win.x1)))
        if hit is None:
            self._status("Searching for Vortex download button...")
            return

        sig = dialog_signature(img, win, hit.y)
        if self._advance_guard is not None:
            previous, since = self._advance_guard
            if not dialog_changed(previous, sig):
                waited = self._clock() - since
                if waited < ADVANCE_TIMEOUT:
                    self._status("Waiting for Vortex to move to the next mod...")
                    return
                log.info("Vortex still on the same mod after %.0fs, retrying", waited)
            self._advance_guard = None

        self._status("Clicking Vortex download button")
        if self._click(hit):
            self._clicked_sig = sig
            self.state = "website"

    def _download_started(self) -> None:
        """The mod's download is under way: wait for Vortex's next mod."""
        self._web_misses = 0
        if self._clicked_sig is not None:
            self._advance_guard = (self._clicked_sig, self._clock())
        self.state = "vortex"

    def _website(self, img: np.ndarray) -> None:
        # only inside the browser (much less to search); whole screen if unknown
        browser = self._screen.browser_window()
        hit = self._finder.find(img, "website", browser)
        if hit is not None:
            self._status("Clicking website download button")
            if not self._click(hit):
                return
            self._download_started()
            self._sleep(self._click_delay)  # let the download start
            return

        # The page may already say "Your download is starting" (e.g. this
        # click went through on an earlier pass): done, don't scroll or retry.
        if self._finder.find(img, "starting", browser) is not None:
            self._status("Download already starting, back to Vortex")
            self._download_started()
            return

        if self._web_misses >= WEB_RETRY_LIMIT:
            self._status("Website button missing, rechecking Vortex")
            self._web_misses = 0
            self.state = "vortex"
            return
        self._web_misses += 1
        self._screen.scroll_browser()
        self._status(f"Searching for website download button ({self._web_misses}/{WEB_RETRY_LIMIT})")
