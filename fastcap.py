"""Fast screen capture on Windows (DXGI Desktop Duplication, via bettercam): a 1080p grab takes a few ms
instead of ~20-40 ms with the normal method (mss / BitBlt).

Safety: it switches itself on only if its first picture matches the normal method's picture of the same area,
and any error (screen locked, display changed, no GPU support, remote desktop ...) falls back to the normal
method. Desktop Duplication only hands out a new picture when the screen changed, so the last one is kept and
re-used while nothing changes."""
from __future__ import annotations

import threading
import time

import numpy as np

_state = {"cams": {}, "frames": {}, "fails": 0, "off": None, "lock": threading.Lock(), "stale_since": None}
MAX_AGE = 0.25          # seconds: an older picture is never used


def _factory():
    import bettercam
    for k, v in vars(bettercam).items():
        if k.endswith("__factory"):
            return v
    raise RuntimeError("bettercam factory not found")


def _cam_for(box):
    """The capture object for the monitor that holds the whole box, plus that monitor's top-left corner."""
    f = _factory()
    l, t, w, h = box["left"], box["top"], box["width"], box["height"]
    for d, outs in enumerate(f.outputs):
        for o, output in enumerate(outs):
            output.update_desc()
            r = output.desc.DesktopCoordinates
            if r.left <= l and r.top <= t and l + w <= r.right and t + h <= r.bottom:
                key = (d, o)
                if key not in _state["cams"]:
                    _state["cams"][key] = f.create(device_idx=d, output_idx=o, output_color="BGRA",
                                                   max_buffer_len=2)
                return key, _state["cams"][key], (r.left, r.top)
    return None, None, None


def _grab_dxgi(box):
    key, cam, (ox, oy) = _cam_for(box)
    if cam is None:
        return None                                   # spans two monitors: let the normal method do it
    frame = cam.grab()                                # whole monitor; None = nothing changed since last time
    now = time.time()
    if frame is not None:
        _state["frames"][key] = (frame, now)
        _state["stale_since"] = None
    held = _state["frames"].get(key)
    if held is None:
        return None
    frame, t = held
    if now - t > MAX_AGE:
        # no new picture for a while: the game normally changes every frame, so the duplication may have been cut
        # off (screen-capture tools, a UAC prompt, display changes ...). Never act on an old picture: the normal
        # method takes this one, and if it keeps happening the fast method is switched off.
        since = _state.get("stale_since") or now
        _state["stale_since"] = since
        if now - since > 2.0:
            _state["off"] = "stopped delivering new pictures"
        return None
    x, y = box["left"] - ox, box["top"] - oy
    crop = frame[y:y + box["height"], x:x + box["width"]]
    if crop.shape[0] != box["height"] or crop.shape[1] != box["width"]:
        return None
    return np.ascontiguousarray(crop[:, :, :3])       # BGRA -> BGR


def grab(box, fallback):
    """box: mss-style {"left","top","width","height"} in desktop pixels. fallback(box) -> BGR image."""
    st = _state
    if st["off"] is None:                             # first use: switch on only if it matches the normal way
        with st["lock"]:
            if st["off"] is None:
                st["off"] = _self_check(box, fallback)
    if st["off"]:
        return fallback(box)
    try:
        img = _grab_dxgi(box)
        st["fails"] = 0
    except Exception:
        img = None
        st["fails"] += 1
        if st["fails"] >= 5:                          # keeps failing: use the normal method from now on
            st["off"] = "failed repeatedly"
    return img if img is not None else fallback(box)


def _self_check(box, fallback):
    """Returns None-ish (False) when the fast way works and gives the same picture, else why not (str)."""
    try:
        import bettercam  # noqa: F401
    except Exception as e:
        return f"not available ({e})"
    try:
        diffs = []
        for _ in range(3):                            # (the game moves: one close match is enough)
            img = None
            end = time.time() + 1.0
            while img is None and time.time() < end:  # the very first frame can take a moment
                img = _grab_dxgi(box)
                if img is None:
                    time.sleep(0.05)
            if img is None:
                return "no picture"
            ref = fallback(box)
            diffs.append(float(np.abs(img.astype(np.int16) - ref.astype(np.int16)).mean()))
            if diffs[-1] <= 6.0:
                return False
            time.sleep(0.1)
        return f"picture differs from the normal capture (avg diff {min(diffs):.1f})"
    except Exception as e:
        return f"error ({e})"


def status() -> str:
    off = _state["off"]
    return "not tried yet" if off is None else "on (DXGI)" if off is False else f"off: {off}"
