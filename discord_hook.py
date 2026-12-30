"""Sends the macro's notifications (and optionally the whole log) to a Discord channel via a webhook.

Discord: channel settings -> Integrations -> Webhooks -> New Webhook -> Copy Webhook URL.
Everything is sent from a background thread, so a slow or dead connection never slows the macro down.
"""
import json
import logging
import queue
import re
import ssl
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone

UA = "DiscordBot (https://discord.com, 1.0) ps99-sniper"
URL_RE = re.compile(r"^https://(?:ptb\.|canary\.)?discord(?:app)?\.com/api/webhooks/\d+/[\w-]+/?$")
NAME = "PS99 Sniper"
FOUND_ROLE = "1586970736709345352"      # the "ping if found" role until another one is typed in Settings

GREEN, GOLD, RED, PURPLE = 0x57F287, 0xF1C40F, 0xED4245, 0x8B7CF6

_q: "queue.Queue" = queue.Queue()
_url = None
_role = None          # role ID to @ping on purchases
_found_role = None    # role ID to @ping for "ping if found" pets
_worker = None
sender = None         # the bot's send(payload, picture's path, buttons) -> sent?  Only a bot's messages can have buttons
_lock = threading.Lock()
_log_buf: list[str] = []
_log_handler = None


def valid(url: str) -> bool:
    return bool(url) and bool(URL_RE.match(url.strip()))


def _ctx():
    try:
        import certifi                                   # if it happens to be installed, it's the safest bundle
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def _jpeg(path, max_w=1600):
    """A screenshot shrunk to a small JPEG (Discord caps upload size)."""
    try:
        import cv2
        img = cv2.imread(path)
        if img is None:
            return None
        if img.shape[1] > max_w:
            f = max_w / img.shape[1]
            img = cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 80])
        return buf.tobytes() if ok else None
    except Exception:
        return None


def picture_name(picture: bytes) -> str:
    return "prices.png" if picture[:4] == b"\x89PNG" else "screen.jpg"


def with_picture(payload, *pictures):
    """A message and its pictures (JPEG or PNG bytes) as one upload. -> (body, content type)"""
    b = uuid.uuid4().hex
    parts = [f'--{b}\r\nContent-Disposition: form-data; name="payload_json"\r\n'
             f'Content-Type: application/json\r\n\r\n{json.dumps(payload)}\r\n'.encode()]
    for i, p in enumerate(pictures):
        name = picture_name(p)
        parts += [f'--{b}\r\nContent-Disposition: form-data; name="files[{i}]"; filename="{name}"\r\n'
                  f'Content-Type: image/{"png" if name.endswith("png") else "jpeg"}\r\n\r\n'.encode(), p, b"\r\n"]
    return b"".join(parts) + f"--{b}--\r\n".encode(), f"multipart/form-data; boundary={b}"


def _post(url, payload, image_path=None, tries=3):
    """One webhook call. Returns (ok, message)."""
    body, ctype = json.dumps(payload).encode(), "application/json"
    if image_path:
        data = _jpeg(image_path)
        if data:
            for e in payload.get("embeds", [])[:1]:
                e["image"] = {"url": "attachment://screen.jpg"}
            body, ctype = with_picture(payload, data)
    for _ in range(tries):
        req = urllib.request.Request(url.strip(), data=body, method="POST",
                                     headers={"Content-Type": ctype, "User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=15, context=_ctx()):
                return True, "sent"
        except urllib.error.HTTPError as e:
            if e.code == 429:                            # rate limited: wait as long as Discord asks
                try:
                    wait = float(json.loads(e.read().decode() or "{}").get("retry_after", 2))
                except Exception:
                    wait = 2
                time.sleep(min(max(wait, 0.5), 30))
                continue
            if e.code in (401, 404):
                return False, "Discord doesn't know this webhook (deleted, or the link is wrong)"
            return False, f"Discord answered {e.code}"
        except Exception as e:
            return False, f"couldn't reach Discord ({e})"
    return False, "Discord kept rate-limiting"


def _run():
    last_flush = time.time()
    while True:
        try:
            item = _q.get(timeout=1)
        except queue.Empty:
            item = None
        if item is not None:
            url, (payload, image) = _url, item
            buttons = payload.pop("buttons", None)
            try:
                sent = bool(buttons and sender and sender(payload, image, buttons))
            except Exception:
                sent = False
            if url and not sent:                         # (no bot, or it may not write there: without the button)
                _post(url, payload, image)
            _q.task_done()
        if time.time() - last_flush >= 4:
            last_flush = time.time()
            _flush_log()


def _flush_log():
    with _lock:
        lines = _log_buf[:]
        _log_buf.clear()
    if not lines or not _url:
        return
    chunk = ""
    for ln in lines:
        ln = ln.replace("```", "'''")[:1800]
        if len(chunk) + len(ln) + 1 > 1850:
            _post(_url, {"username": NAME, "content": f"```\n{chunk}```"})
            chunk = ""
        chunk += ln + "\n"
    if chunk:
        _post(_url, {"username": NAME, "content": f"```\n{chunk}```"})


def role_id(text) -> str | None:
    """A role ID from what the user pasted: 1234567890123456789, <@&1234…>, or a role link. None if there isn't one."""
    m = re.search(r"(\d{15,22})", str(text or ""))
    return m.group(1) if m else None


def _ping(payload, *roles):
    roles = list(dict.fromkeys(roles))
    payload["content"] = " ".join(f"<@&{r}>" for r in roles)
    payload["allowed_mentions"] = {"parse": [], "roles": roles}       # ping exactly these roles, nothing else
    return payload


def configure(url: str | None, role: str | None = None, found_role: str | None = None):
    """Turn sending on (valid webhook URL) or off (None / empty). role: role ID to ping on purchases.
    found_role: role ID to ping when a "ping if found" pet is listed."""
    global _url, _worker, _role, _found_role
    _role, _found_role = role_id(role), role_id(found_role)
    _url = url.strip() if url and valid(url) else None
    if _url and _worker is None:
        _worker = threading.Thread(target=_run, daemon=True)
        _worker.start()
    return _url is not None


def enabled() -> bool:
    return _url is not None


def event(title: str, message: str = "", color: int = PURPLE, image: str | None = None, ping: bool | str = False,
          buttons: list | None = None):
    """A notification card in the channel (with a screenshot if image is a file path).
    ping=True also @mentions the purchase role, ping="found" the found role, if one is set. ping="trouble" (the macro
    needs you): the purchase role, or the found role if there is no other."""
    if not _url:
        return
    embed = {"title": str(title)[:250], "description": str(message)[:4000], "color": color,
             "timestamp": datetime.now(timezone.utc).isoformat()}
    payload = {"username": NAME, "embeds": [embed]}
    role = _found_role if ping == "found" else (_role or _found_role) if ping == "trouble" else _role
    if ping and role:
        _ping(payload, role)
    if buttons:
        payload["buttons"] = buttons
    _q.put((payload, image))


class LogHandler(logging.Handler):
    """Collects log lines; the background thread posts them every few seconds in one message."""
    def emit(self, record):
        try:
            line = self.format(record)
        except Exception:
            return
        with _lock:
            _log_buf.append(line)


def attach_log(logger: logging.Logger, on: bool):
    global _log_handler
    if _log_handler is not None:
        logger.removeHandler(_log_handler)
        _log_handler = None
    if on and _url:
        _log_handler = LogHandler()
        _log_handler.setFormatter(logging.Formatter("%(asctime)s  %(message)s", "%H:%M:%S"))
        logger.addHandler(_log_handler)


def flush(timeout: float = 8):
    """Send everything still waiting (used when the macro stops)."""
    if not _url:
        return
    end = time.time() + timeout
    _flush_log()
    while _q.unfinished_tasks and time.time() < end:
        time.sleep(0.1)


def test(url: str, role: str | None = None, found_role: str | None = None):
    """Send a test message right now (pinging the roles that are given). Returns (ok, message)."""
    if not valid(url):
        return False, "That isn't a Discord webhook link (it should start with https://discord.com/api/webhooks/)"
    r, fr = role_id(role), role_id(found_role)
    if (role and str(role).strip() and not r) or (found_role and str(found_role).strip() and not fr):
        return False, "That isn't a role ID (it's a long number - see the help text under the box)"
    desc = "Purchases, dry-run finds, recognizer checks, disconnects and stops will show up here."
    if r:
        desc += f"\n<@&{r}> gets pinged on every purchase."
    if fr:
        desc += f"\n<@&{fr}> gets pinged for \"Ping if found\" and \"Ping if close\"."
    payload = {"username": NAME, "embeds": [{
        "title": "✅ PS99 Sniper is connected", "color": GREEN, "description": desc,
        "timestamp": datetime.now(timezone.utc).isoformat()}]}
    roles = [x for x in (r, fr) if x]
    return _post(url, _ping(payload, *roles) if roles else payload)
