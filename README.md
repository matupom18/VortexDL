# VortexDL

VortexDL clicks through the mod downloads of a **Vortex collection** for you, on a free (non-Premium) Nexus Mods account.

Without Premium, Vortex makes you start every mod's download by hand, and a collection can have hundreds of mods. VortexDL watches the screen and repeats:

1. Click **Download manually** in Vortex's *Download mod* dialog.
2. Wait for the mod page to open in the browser, scroll down, and click **Slow download**. If the page already says **Your download is starting**, skip the click.
3. Wait for Vortex to show the next mod, then go back to step 1.

VortexDL is a trimmed-down [NexusAutoDL](../NexusAutoDL), keeping only what `python main.py --vortex --keep-windows` used. It runs on **Windows** only.

## Install

You need Python 3.10 or newer.

```powershell
cd C:\DEV\VortexDL
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```

## Usage

1. Open Vortex and start installing a collection: click **Add to Vortex** on the Nexus site, or **Install** in Vortex.
2. Open a browser (Chrome, Edge or Firefox) that is signed in to Nexus Mods.
3. Run:

```powershell
.venv\Scripts\activate
python main.py --split
```

`--split` arranges the windows before scanning starts:
- The browser goes on the left half of the screen and Vortex on the right half.
- Vortex won't go narrower than about 1026 px; the browser gets whatever width is left.
- With two monitors the windows go on monitor 2, otherwise on the primary monitor.
- The windows meet exactly and stay clear of the taskbar.

Press **Ctrl+C** to stop. VortexDL prints how many clicks it made; the full log is in `vortexdl.log`.

While it runs:
- Don't minimize Vortex or the browser, and don't cover them with other windows.
- VortexDL moves the mouse to click and then puts it back, so don't use the PC for anything else.
- The display and PC won't go to sleep until VortexDL stops.

### Options

| Option | Default | What it does |
|---|---|---|
| `--split` | off | Arrange windows: browser left, Vortex right (on monitor 2 if there is one) |
| `--browser chrome\|edge\|firefox` | – | With `--split`: launch this browser if it isn't open |
| `--click-delay` | `2.0` | Seconds to wait between scan passes |
| `--min-matches` | `8` | Minimum SIFT matches that count as finding the Vortex button |
| `--ratio` | `0.75` | Lowe ratio test threshold (lower is stricter) |
| `--verbose` | off | Debug logging |
| `--vortex`, `--keep-windows` | – | Accepted so the old NexusAutoDL command still works; they change nothing |

## How it works

On every pass (each `--click-delay` seconds) VortexDL takes one screenshot of all monitors and acts on its current state:

- **Waiting for Vortex:** finds the Download manually button inside the Vortex window and clicks it. It also remembers what the mod card in the *Download mod* dialog looks like.
- **Waiting for the website:** searches the browser window for the Slow download button and clicks it.
  - If the page says *Your download is starting*, the download is already under way, so it goes straight back to Vortex.
  - If neither is found, it scrolls the page down about 400 px and tries again. After 5 misses it goes back to checking Vortex.
- **Duplicate-tab guard:** Vortex keeps showing the same mod until that mod's download actually starts. Clicking Download manually again during that time would open a second tab. VortexDL therefore waits for the mod card to change. If it is still the same mod after 30 seconds, VortexDL clicks again.

Finding a button takes two steps:
1. SIFT feature matching finds roughly where the button is.
2. Multi-scale template matching pins its exact position: a coarse pass on a half-size image, then a fine pass at full size around that spot.

If the template-matching score is below 0.8, VortexDL doesn't click, because a click there could miss the button. Finding the Vortex button takes about 0.15 s per pass.

## Layout

| File | Job |
|---|---|
| `main.py` | CLI, logging setup, starts the scan |
| `scanner.py` | The Vortex → website → Vortex loop, retries, the duplicate-tab guard |
| `detector.py` | `Detector.find(img, "vortex" \| "website" \| "starting", region)`: SIFT + template matching |
| `desktop.py` | Screenshots, finding windows, clicking, scrolling, arranging windows, keep-awake (Win32 via ctypes) |
| `assets/` | Reference images: the Vortex button (normal / focused / hover), the Slow download button, and the "Your download is starting" text |
| `tests/` | Detection on real screenshots, and the scanner's state machine run against a fake screen |

`Scanner` takes the screen (`Screen`) and the button finder (`Finder`) as arguments, so tests can pass in fakes without a real display or Vortex.

## Tests

```powershell
.venv\Scripts\python -m pytest
```

## Troubleshooting

| Symptom | Try |
|---|---|
| Stuck on `Searching for Vortex download button...` | Check that the *Download mod* dialog is open and not covered. If Vortex changed how the button looks, capture the new button and replace the image in `assets/`. |
| Website button not found after 5 tries | A popup (e.g. Requirements) may be covering the page. Close it, or capture a screenshot so support for it can be added. |
| Clicks land in the wrong place on monitors with different scaling | Set every monitor to the same Display scale. |
| `Could not move cursor` | The screen is locked or a UAC prompt is open. VortexDL carries on once it is unlocked. |
