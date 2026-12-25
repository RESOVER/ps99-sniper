"""Fast screen capture on macOS (ScreenCaptureKit, macOS 12.3+) - the Mac counterpart of fastcap.py (Windows DXGI).

macOS streams the main display to the app, already scaled by the graphics chip to the size the macro works at
(about 1080p detail, whatever the Retina screen is). A grab is then just a crop of the newest frame: a few ms
instead of ~20-60 ms for asking macOS for a fresh picture each time (the plain way, macplat.capture).

Safety, like fastcap.py:
  * it switches itself on only if its first picture matches the plain way's picture of the same area
  * a frame older than MAX_AGE is never used: the plain way is used for that grab (macOS sends no frames while
    nothing on screen moves; the game itself always moves)
  * any error (display changed, permission gone ...) -> off; the plain way is used from then on.
Frames are only converted to pixels when asked for, and only the asked-for area: the stream itself costs
next to nothing."""
from __future__ import annotations

import threading
import time

import numpy as np

MAX_AGE = 0.25          # seconds: an older picture is never used
FPS = 60

_state = {"stream": None, "out": None, "off": None, "lock": threading.Lock(), "frame": None, "t": 0.0,
          "geom": None, "checked": False, "started": 0.0, "queue": None, "frames": 0}


def status() -> str:
    if _state["off"]:
        return f"off ({_state['off']})"
    if _state["stream"] is None:
        return "not started"
    return (f"on ({_state['frames']} frames, {_state.get('stale', 0)} grabs fell back: nothing moved)"
            if _state["checked"] else "starting")


def _off(why: str) -> None:
    _state["off"] = why
    st = _state["stream"]
    with _state["lock"]:
        _state["stream"], _state["frame"] = None, None
    if st is not None:
        done = threading.Event()
        try:
            st.stopCaptureWithCompletionHandler_(lambda err: done.set())
            done.wait(2)                                     # (stopped before the program goes away)
        except Exception:
            pass


def stop() -> None:
    """Stop the stream (the app is closing)."""
    if _state["stream"] is not None:
        _off("stopped")


import atexit  # noqa: E402
atexit.register(stop)


def _start(scale: float) -> None:
    import objc
    import Quartz
    import ScreenCaptureKit as SCK
    import CoreMedia
    from Foundation import NSObject
    import dispatch

    got, holder = threading.Event(), {}

    def on_content(content, error):
        holder["c"], holder["e"] = content, error
        got.set()
    SCK.SCShareableContent.getShareableContentWithCompletionHandler_(on_content)
    if not got.wait(5) or holder.get("c") is None:
        raise RuntimeError(f"no shareable content ({holder.get('e')})")
    main = Quartz.CGMainDisplayID()
    disp = [d for d in holder["c"].displays() if d.displayID() == main]
    if not disp:
        raise RuntimeError("main display not offered")
    disp = disp[0]
    b = Quartz.CGDisplayBounds(main)
    dl, dt, dw, dh = b.origin.x, b.origin.y, b.size.width, b.size.height
    pw, ph = int(round(dw * scale)), int(round(dh * scale))

    filt = SCK.SCContentFilter.alloc().initWithDisplay_excludingWindows_(disp, [])
    cfg = SCK.SCStreamConfiguration.alloc().init()
    cfg.setWidth_(pw)
    cfg.setHeight_(ph)
    cfg.setPixelFormat_(1111970369)                          # kCVPixelFormatType_32BGRA ('BGRA')
    cfg.setMinimumFrameInterval_(CoreMedia.CMTimeMake(1, FPS))
    cfg.setQueueDepth_(4)
    cfg.setShowsCursor_(False)                               # (the plain way doesn't show the cursor either)
    try:
        cfg.setScalesToFit_(True)
    except Exception:
        pass

    complete = getattr(SCK, "SCFrameStatusComplete", 0)
    status_key = getattr(SCK, "SCStreamFrameInfoStatus", "SCStreamFrameInfoStatus")

    cls = _state.get("cls")
    if cls is None:                                          # (an Objective-C class can only be defined once)
        cls = _state["cls"] = _output_class(objc, NSObject, CoreMedia, SCK, complete, status_key)
    out = cls.alloc().init()
    stream = SCK.SCStream.alloc().initWithFilter_configuration_delegate_(filt, cfg, None)
    q = dispatch.dispatch_queue_create(b"ps99.capture", None)
    ok, err = stream.addStreamOutput_type_sampleHandlerQueue_error_(out, 0, q, None)
    if not ok:
        raise RuntimeError(f"addStreamOutput failed ({err})")
    started, res = threading.Event(), {}

    def on_start(error):
        res["e"] = error
        started.set()
    stream.startCaptureWithCompletionHandler_(on_start)
    if not started.wait(5) or res.get("e") is not None:
        raise RuntimeError(f"stream didn't start ({res.get('e')})")
    _state.update(stream=stream, out=out, queue=q, geom=(dl, dt, dw, dh, pw, ph, scale), started=time.time())


def _output_class(objc, NSObject, CoreMedia, SCK, complete, status_key):
    class PS99CaptureOutput(NSObject, protocols=[objc.protocolNamed("SCStreamOutput")]):
        def stream_didOutputSampleBuffer_ofType_(self, stream, sbuf, kind):
            if kind != 0 or _state["stream"] is None:        # SCStreamOutputTypeScreen; (stopping: ignore)
                return
            try:
                atts = CoreMedia.CMSampleBufferGetSampleAttachmentsArray(sbuf, False)
                st = atts[0].get(status_key) if atts and len(atts) else complete
                now = time.time()
                if st is not None and int(st) != complete:   # idle / blank / ...: the last frame is still current
                    if int(st) == getattr(SCK, "SCFrameStatusIdle", 1):
                        _state["t"] = now
                    return
                pb = CoreMedia.CMSampleBufferGetImageBuffer(sbuf)
                if pb is None:
                    return
                with _state["lock"]:
                    _state["frame"] = (sbuf, pb)             # (kept: converted only when someone asks)
                    _state["t"] = now
                    _state["frames"] += 1
            except Exception:
                pass
    return PS99CaptureOutput


def _crop(box) -> np.ndarray | None:
    """The asked-for area (points) out of the newest frame, as BGR at the stream's scale; None if not possible."""
    import Quartz
    dl, dt, dw, dh, pw, ph, scale = _state["geom"]
    l, t, w, h = box["left"] - dl, box["top"] - dt, box["width"], box["height"]
    if l < 0 or t < 0 or l + w > dw + 0.5 or t + h > dh + 0.5:
        return None                                          # (not all on the main display)
    with _state["lock"]:
        fr = _state["frame"]
        if fr is None:
            return None
        _sbuf, pb = fr
        Quartz.CVPixelBufferLockBaseAddress(pb, 1)           # read-only
        try:
            fw, fh = Quartz.CVPixelBufferGetWidth(pb), Quartz.CVPixelBufferGetHeight(pb)
            bpr = Quartz.CVPixelBufferGetBytesPerRow(pb)
            base = Quartz.CVPixelBufferGetBaseAddress(pb)
            if not base or (fw, fh) != (pw, ph):
                return None
            full = np.frombuffer(base.as_buffer(bpr * fh), dtype=np.uint8).reshape(fh, bpr // 4, 4)
            x0, y0 = int(round(l * scale)), int(round(t * scale))
            x1, y1 = min(fw, x0 + max(1, int(round(w * scale)))), min(fh, y0 + max(1, int(round(h * scale))))
            return np.ascontiguousarray(full[y0:y1, x0:x1, :3])     # (copied before the buffer is unlocked)
        finally:
            Quartz.CVPixelBufferUnlockBaseAddress(pb, 1)


def grab(box: dict, scale: float, plain) -> np.ndarray:
    """box = {"left", "top", "width", "height"} in points; plain(box, scale) = the normal way (also the fallback)."""
    if _state["off"]:
        return plain(box, scale)
    try:
        if _state["stream"] is None:
            _start(scale)
        elif _state["geom"][6] != scale:
            _off("the working scale changed")
            return plain(box, scale)
        now = time.time()
        age = now - _state["t"]
        if _state["frame"] is None or age > MAX_AGE:
            _state["stale"] = _state.get("stale", 0) + 1
            return plain(box, scale)
        img = _crop(box)
        if img is None:
            return plain(box, scale)
        want = (max(1, int(round(box["width"] * scale))), max(1, int(round(box["height"] * scale))))
        if (img.shape[1], img.shape[0]) != want:
            import cv2
            img = cv2.resize(img, want, interpolation=cv2.INTER_AREA)
        if not _state["checked"]:
            # first picture: must match the plain way's picture of the same area
            ref = plain(box, scale)
            if ref is None or ref.shape != img.shape:
                _off("first picture has the wrong size")
                return ref if ref is not None else img
            diff = float(np.mean(np.abs(ref.astype(np.int16) - img.astype(np.int16))))
            if diff > 12:
                _off(f"first picture differs from the plain capture (mean diff {diff:.1f})")
                return ref
            _state["checked"] = True
        return img
    except Exception as e:
        _off(f"error: {e}"[:400])
        return plain(box, scale)
