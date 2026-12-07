"""Find Nexus/Vortex download buttons in a screenshot.

SIFT says "the button is somewhere here"; multi-scale template matching then
pins its exact centre (the SIFT centroid drifts toward nearby text that shares
words with the button, e.g. a "Download mod" heading above "Download manually").
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import NamedTuple, Optional

import cv2
import numpy as np

log = logging.getLogger(__name__)

ASSETS_DIR = Path(__file__).parent / "assets"

# Each button can look several ways: Vortex leaves a focus outline or hover
# fill on its button after a click elsewhere.
TEMPLATES: dict[str, list[str]] = {
    "vortex": [
        "VortexDownloadButtonNew.png",
        "VortexDownloadButtonNewFocused.png",
        "VortexDownloadButtonNewHover.png",
    ],
    "website": ["WebsiteDownloadButtonNew.png"],
    # Nexus page text "Your download is starting": the download is already
    # under way (no Slow download button left to click)
    "starting": ["DownloadStarting.png"],
}
WEBSITE_MIN_MATCHES = 6

SCALES = np.arange(0.4, 1.81, 0.05)  # coarse sweep
FINE_OFFSETS = np.arange(-0.04, 0.041, 0.01)  # refine around best coarse scale
MIN_SCORE = 0.8  # below this, SIFT matched text near the button, not the button


class Rect(NamedTuple):
    x1: int
    y1: int
    x2: int
    y2: int


class Hit(NamedTuple):
    x: int
    y: int
    matches: int


class _Template(NamedTuple):
    gray: np.ndarray
    desc: np.ndarray


class Detector:
    """`find(img, button, region)` -> centre of the button in `img`, or None."""

    def __init__(
        self, min_matches: int = 8, ratio: float = 0.75, assets_dir: Path = ASSETS_DIR
    ) -> None:
        self._sift = cv2.SIFT_create()
        self._matcher = cv2.BFMatcher(cv2.NORM_L2, crossCheck=False)
        self._ratio = ratio
        self._min_matches = {"vortex": min_matches, "website": WEBSITE_MIN_MATCHES,
                             "starting": WEBSITE_MIN_MATCHES}
        self._templates = {
            button: [self._load(assets_dir / name) for name in names]
            for button, names in TEMPLATES.items()
        }

    def _load(self, path: Path) -> _Template:
        img = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        if img is None:
            raise FileNotFoundError(f"Asset not found: {path}")
        _, desc = self._sift.detectAndCompute(img, None)
        return _Template(img, desc)

    def find(
        self, img: np.ndarray, button: str, region: Optional[Rect] = None
    ) -> Optional[Hit]:
        """Search RGB `img` (optionally only inside `region`) for `button`."""
        ox = oy = 0
        if region:
            x1, y1 = max(0, region.x1), max(0, region.y1)
            x2, y2 = min(img.shape[1], region.x2), min(img.shape[0], region.y2)
            if x2 <= x1 or y2 <= y1:
                return None
            img, ox, oy = img[y1:y2, x1:x2], x1, y1

        gray = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
        kps, des = self._sift.detectAndCompute(gray, None)
        if des is None or not kps:
            return None

        # SIFT-match every template (cheap), then pixel-check them from the
        # most SIFT matches down; the first that passes is the answer, so the
        # costly check usually runs once.
        scored = sorted(
            ((len(good), t, good) for t in self._templates[button]
             if len(good := self._good_matches(t, des)) >= self._min_matches[button]),
            key=lambda item: item[0], reverse=True,
        )
        best: Optional[Hit] = None
        for _, template, good in scored:
            if best := self._confirm(template, kps, good, gray, button):
                break
        if best is None:
            return None
        log.info("Detected %s at (%d, %d), %d matches", button, best.x + ox, best.y + oy, best.matches)
        return Hit(best.x + ox, best.y + oy, best.matches)

    def _good_matches(self, template: _Template, des: np.ndarray) -> list:
        if template.desc is None:
            return []
        return [
            pair[0]
            for pair in self._matcher.knnMatch(template.desc, des, k=2)
            if len(pair) == 2 and pair[0].distance < self._ratio * pair[1].distance
        ]

    def _confirm(self, template: _Template, kps, good: list, gray: np.ndarray, button: str) -> Optional[Hit]:
        """Pin the button with template matching near the SIFT keypoints
        (it lies within one largest-scale template size of them)."""
        pts = np.float32([kps[m.trainIdx].pt for m in good])
        margin = int(max(template.gray.shape) * SCALES[-1])
        x1 = max(0, int(pts[:, 0].min()) - margin)
        y1 = max(0, int(pts[:, 1].min()) - margin)
        x2 = min(gray.shape[1], int(pts[:, 0].max()) + margin)
        y2 = min(gray.shape[0], int(pts[:, 1].max()) + margin)
        spot = _localize(template.gray, gray[y1:y2, x1:x2])
        if spot is None or spot[2] < MIN_SCORE:
            log.debug("%s: %d SIFT matches but template score too low", button, len(good))
            return None
        return Hit(spot[0] + x1, spot[1] + y1, len(good))


def _best(gray: np.ndarray, template: np.ndarray, scales) -> Optional[tuple[int, int, float, float]]:
    """Best (centre x, centre y, score, scale) of `template` in `gray`."""
    best = None
    for scale in scales:
        scaled = cv2.resize(template, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        h, w = scaled.shape[:2]
        if h < 8 or w < 8 or h > gray.shape[0] or w > gray.shape[1]:
            continue
        _, score, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(gray, scaled, cv2.TM_CCOEFF_NORMED))
        if best is None or score > best[2]:
            best = (x + w // 2, y + h // 2, float(score), float(scale))
    return best


COARSE = 0.5  # coarse scale sweep runs on half-size images (~4x cheaper)


def _localize(template: np.ndarray, gray: np.ndarray) -> Optional[tuple[int, int, float]]:
    """Best (x, y, score) of `template` in `gray` over a range of scales:
    a coarse sweep at half size, then a fine sweep at full size right
    around the coarse hit."""
    small = cv2.resize(gray, None, fx=COARSE, fy=COARSE, interpolation=cv2.INTER_AREA)
    small_t = cv2.resize(template, None, fx=COARSE, fy=COARSE, interpolation=cv2.INTER_AREA)
    coarse = _best(small, small_t, SCALES)
    if coarse is None:  # too small at half size: sweep at full size instead
        full = _best(gray, template, SCALES)
        return full[:3] if full else None
    cx, cy, scale = int(coarse[0] / COARSE), int(coarse[1] / COARSE), coarse[3]
    th, tw = template.shape[:2]
    mx, my = int(tw * (scale + 0.1)), int(th * (scale + 0.1))
    x1, y1 = max(0, cx - mx), max(0, cy - my)
    roi = gray[y1:cy + my, x1:cx + mx]
    fine = _best(roi, template, scale + FINE_OFFSETS)
    if fine is None:
        return None
    return fine[0] + x1, fine[1] + y1, fine[2]
