# VortexDL

A trimmed version of NexusAutoDL. It has one mode, `--vortex --keep-windows`: click Vortex's **Download manually** button, then the Nexus page's **Slow download** button, then move on to the next mod.

```
python -m venv .venv && .venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python main.py --vortex --keep-windows
```

To put the browser on the left and Vortex on the right first (on monitor 2 if you have two, else the primary), add `--split`; `--browser chrome|firefox|edge` also launches that browser if it isn't open:

```
.venv\Scripts\python main.py --vortex --keep-windows --split --browser chrome
```

Keep Vortex and the browser visible (not minimized). Press Ctrl+C to stop. Logs go to `vortexdl.log`.

| Module | Job |
|---|---|
| `scanner.py` | The loop: Vortex → website → Vortex. Waits up to 30 s for the next mod so it doesn't open duplicate tabs |
| `detector.py` | `Detector.find(img, "vortex" \| "website", region)`: SIFT + multi-scale template matching |
| `desktop.py` | Screenshot of every monitor, the Vortex window rect, clicking, keep-awake (Win32 via ctypes) |
| `main.py` | CLI |

Tests: `python -m pytest`
