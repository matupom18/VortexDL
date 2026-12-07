"""The Windows desktop: screenshot, Vortex window, mouse, keep-awake.

Every coordinate in and out of `Desktop` is in screenshot (image) pixels; the
offset to screen coordinates of the virtual desktop stays inside.
Windows are never moved or resized (the old --keep-windows behaviour).
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Optional

import cv2
import mss
import numpy as np

from detector import Rect

log = logging.getLogger(__name__)

MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_WHEEL = 0x0800
WHEEL_DELTA = 120
ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ES_DISPLAY_REQUIRED = 0x00000002


class Desktop:
    def __init__(self) -> None:
        self._user32 = ctypes.windll.user32
        try:  # window rects and screenshots both in physical pixels
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except OSError:
            self._user32.SetProcessDPIAware()
        self._mss = mss.mss()
        whole = self._mss.monitors[0]  # the full virtual desktop, all monitors
        self._region = {k: whole[k] for k in ("left", "top", "width", "height")}
        self.left: int = whole["left"]
        self.top: int = whole["top"]
        log.info("Capturing %s", self._region)

    def capture(self) -> np.ndarray:
        """RGB screenshot of every monitor."""
        return cv2.cvtColor(np.array(self._mss.grab(self._region)), cv2.COLOR_BGRA2RGB)

    def vortex_window(self) -> Optional[Rect]:
        """The Vortex window's rect in image pixels, or None if it isn't open."""
        hwnd = self._user32.FindWindowW(None, "Vortex")
        if not hwnd:
            return None
        r = wt.RECT()
        if not self._user32.GetWindowRect(hwnd, ctypes.byref(r)):
            return None
        return Rect(r.left - self.left, r.top - self.top, r.right - self.left, r.bottom - self.top)

    def screen_x(self, img_x: int) -> int:
        return img_x + self.left

    def click(self, x: int, y: int) -> bool:
        """Left-click image point (x, y) and put the cursor back.

        False when Windows refuses to move the cursor (locked screen, UAC
        prompt); the caller tries again on a later pass.
        """
        sx, sy = x + self.left, y + self.top
        before = wt.POINT()
        self._user32.GetCursorPos(ctypes.byref(before))
        if not self._user32.SetCursorPos(sx, sy):
            log.warning("Could not move cursor to (%d, %d); screen locked? Will retry.", sx, sy)
            return False
        self._user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        time.sleep(0.1)
        self._user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        log.info("Clicked at (%d, %d)", sx, sy)
        self._user32.SetCursorPos(before.x, before.y)
        return True

    def browser_window(self) -> Optional[Rect]:
        """The browser window's rect in image pixels, or None."""
        hwnd = _find_browser(self._user32, list(BROWSER_TITLES))
        if not hwnd:
            return None
        r = wt.RECT()
        self._user32.GetWindowRect(hwnd, ctypes.byref(r))
        return Rect(r.left - self.left, r.top - self.top, r.right - self.left, r.bottom - self.top)

    def scroll_browser(self, notches: int = 4) -> bool:
        """Scroll the browser page down a little (about 400 px, under one
        screen so the button can't be skipped). False if no browser window.

        In a half-width window the Nexus "Slow download" button sits below
        the fold, so it has to be scrolled into view.
        """
        hwnd = _find_browser(self._user32, list(BROWSER_TITLES))
        if not hwnd:
            return False
        r = wt.RECT()
        self._user32.GetWindowRect(hwnd, ctypes.byref(r))
        before = wt.POINT()
        self._user32.GetCursorPos(ctypes.byref(before))
        # page area: middle of the window, below tabs/toolbar
        if not self._user32.SetCursorPos((r.left + r.right) // 2, r.top + (r.bottom - r.top) * 2 // 3):
            return False
        self._user32.mouse_event(MOUSEEVENTF_WHEEL, 0, 0, ctypes.c_uint32(-WHEEL_DELTA * notches & 0xFFFFFFFF).value, 0)
        time.sleep(0.3)
        self._user32.SetCursorPos(before.x, before.y)
        log.info("Scrolled the browser down")
        return True


SW_RESTORE = 9
BROWSER_TITLES = {  # title suffix that identifies each browser's window
    "chrome": "Google Chrome",
    "firefox": "Mozilla Firefox",
    "edge": "Edge",
}
BROWSER_COMMANDS = {"chrome": "chrome", "firefox": "firefox", "edge": "msedge"}


def _find_browser(user32, names: list[str]) -> int:
    """Handle of the frontmost visible, non-minimized window whose title ends
    with a browser name (EnumWindows walks top-to-bottom in z-order)."""
    found: list[int] = []
    proto = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

    def check(hwnd, _):
        if user32.IsWindowVisible(hwnd) and not user32.IsIconic(hwnd):
            buf = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(hwnd, buf, 512)
            if any(buf.value.endswith(BROWSER_TITLES[n]) for n in names):
                found.append(hwnd)
                return False
        return True

    user32.EnumWindows(proto(check), 0)
    return found[0] if found else 0


def split_screen(browser: Optional[str] = None) -> None:
    """Browser on the left, Vortex on the right, on monitor 2 if there is one
    (else the primary monitor), taskbar excluded. With `browser`, launch it if no window
    of it is open yet; without, use any open Chrome/Firefox/Edge window.
    """
    import subprocess

    user32 = ctypes.windll.user32
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except OSError:
        pass
    names = [browser] if browser else list(BROWSER_TITLES)

    hbrowser = _find_browser(user32, names)
    if not hbrowser and browser:
        log.info("Launching %s", browser)
        subprocess.Popen(f"start {BROWSER_COMMANDS[browser]} https://www.nexusmods.com", shell=True)
        for _ in range(20):  # up to ~10 s for the window to appear
            time.sleep(0.5)
            if hbrowser := _find_browser(user32, names):
                break

    work = _target_work_area(user32)
    height = work.bottom - work.top
    half = (work.right - work.left) // 2

    def move(hwnd: int, x: int, width: int) -> int:
        """Put the *visible* frame at x..x+width, full height; return the
        visible width the window actually took (it may enforce a minimum).

        Windows 10/11 add invisible resize borders (~7 px) around most
        windows, so the outer rect is grown by those borders to make the
        visible edges meet exactly.
        """
        user32.ShowWindow(hwnd, SW_RESTORE)  # un-maximize / un-minimize first
        user32.MoveWindow(hwnd, x, work.top, width, height, True)
        outer, visible = _frames(hwnd)
        bl, bt = visible.left - outer.left, visible.top - outer.top
        br, bb = outer.right - visible.right, outer.bottom - visible.bottom
        took = max(width, visible.right - visible.left)  # minimum width wins
        user32.MoveWindow(hwnd, x - bl, work.top - bt, took + bl + br, height + bt + bb, True)
        _, visible = _frames(hwnd)
        return visible.right - visible.left

    # Vortex goes right. It has a minimum width (about 1040 px), so measure
    # what it really took, pin its right edge to the screen edge, and give the
    # browser whatever is left on the left.
    vortex_left = work.left + half
    hvortex = user32.FindWindowW(None, "Vortex")
    if hvortex:
        took = move(hvortex, vortex_left, half)
        if took > half:
            vortex_left = work.right - took
            move(hvortex, vortex_left, took)
        log.info("Vortex placed on the right (%d px wide)", work.right - vortex_left)
    else:
        log.warning("Vortex window not found, not arranged")

    if hbrowser:
        move(hbrowser, work.left, vortex_left - work.left)
        log.info("Browser placed on the left (%d px wide)", vortex_left - work.left)
    else:
        log.warning("Browser window not found, not arranged")


def _frames(hwnd: int) -> tuple[wt.RECT, wt.RECT]:
    """(outer rect, visible frame) of a window; same rect twice if DWM can't say."""
    outer, visible = wt.RECT(), wt.RECT()
    ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(outer))
    DWMWA_EXTENDED_FRAME_BOUNDS = 9
    if ctypes.windll.dwmapi.DwmGetWindowAttribute(
        wt.HWND(hwnd), DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(visible), ctypes.sizeof(visible)
    ):
        visible = outer
    return outer, visible


def _target_work_area(user32) -> wt.RECT:
    """Work area (taskbar excluded) of the second monitor if there is one,
    else of the primary monitor."""

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT),
                    ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]

    areas: list[tuple[bool, wt.RECT]] = []
    proto = ctypes.WINFUNCTYPE(wt.BOOL, wt.HMONITOR, wt.HDC, ctypes.POINTER(wt.RECT), wt.LPARAM)

    def collect(hmon, _hdc, _rect, _):
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        user32.GetMonitorInfoW(hmon, ctypes.byref(info))
        areas.append((bool(info.dwFlags & 1), info.rcWork))  # 1 = primary
        return True

    user32.EnumDisplayMonitors(None, None, proto(collect), 0)
    secondary = [work for primary, work in areas if not primary]
    if secondary:
        log.info("Arranging on monitor 2")
        return secondary[0]
    log.info("Arranging on the primary monitor")
    return next(work for primary, work in areas if primary)


@contextmanager
def keep_awake() -> Iterator[None]:
    """Stop the display and PC sleeping while the block runs."""
    kernel32 = ctypes.windll.kernel32
    if kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED):
        log.info("Keeping display and system awake while scanning")
    try:
        yield
    finally:
        kernel32.SetThreadExecutionState(ES_CONTINUOUS)
