"""/pause, /start, /status and /update from Discord: your own bot, connected from this app while it is open.

It only takes these four commands, and only in the server your webhook posts to. By default only members with "Manage
Server" can use them (Discord: Server Settings -> Integrations -> the bot, to allow others). The token is only ever
sent to Discord and never logged."""
import json
import random
import threading
import time
import urllib.error
import urllib.request

import discord_hook as D

API = "https://discord.com/api/v10"
COMMANDS = [{"name": "pause", "description": "Pause the PS99 Sniper macro (it finishes what it's doing first)"},
            {"name": "start", "description": "Let the paused PS99 Sniper macro go on"},
            {"name": "status", "description": "Is it running? With a picture of the game, the cheapest prices and what was bought",
             "options": [{"type": 3, "name": "prices", "description": "Last 24 hours if you don't choose", "required": False,
                          "choices": [{"name": "Last 24 hours", "value": "day"},
                                      {"name": "This session", "value": "session"}]},
                         # (one choice, not a yes / no option: Discord would ask "True or False?")
                         {"type": 3, "name": "exclude", "required": False,
                          "description": "Show the cheapest price it skipped, without what you bought",
                          "choices": [{"name": "Purchased", "value": "purchased"}]}]},
            {"name": "update", "description": "Install the newest version. If the macro is running, it goes on by itself afterwards"}]
OLD = ("stats",)                     # (v1.0.87 only: now part of /status)
MANAGE_SERVER = "32"


class _Refused(Exception):
    """Trying again won't help until the settings change."""


def call(method, path, token=None, body=None, pictures=()):
    """One request to Discord (pictures: JPEG / PNG bytes to send along). -> (status, decoded answer)"""
    headers = {"User-Agent": D.UA, "Content-Type": "application/json"}
    data = json.dumps(body).encode() if body is not None else None
    if pictures:
        data, headers["Content-Type"] = D.with_picture(body, *pictures)
    if token:
        headers["Authorization"] = f"Bot {token}"
    req = urllib.request.Request(path if path.startswith("http") else API + path, method=method, headers=headers,
                                 data=data)
    try:
        with urllib.request.urlopen(req, timeout=15, context=D._ctx()) as r:
            raw = r.read()
            return r.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}


class Bot:
    """on_command("pause" | "start" | "status" | "update", who, options) -> the answer to show in Discord, or (answer, list of
    pictures, the answer if the pictures can't be sent).  on_status(state, text): "ok", "wait" or
    "bad" plus words for the Settings page; for "invite" the text is the link that adds the bot to the server."""

    def __init__(self, token: str, webhook: str, on_command, on_status):
        self.token, self.webhook = token.strip(), (webhook or "").strip()
        self.on_command, self.on_status = on_command, on_status
        self._stop = threading.Event()
        self._ws = None
        self._said = None

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()
        return self

    def stop(self):
        self._stop.set()
        ws = self._ws
        if ws:
            try:
                ws.close()
            except Exception:
                pass

    def _say(self, state, text):
        if not self._stop.is_set() and (state, text) != self._said:
            self._said = (state, text)
            self.on_status(state, text)

    def _run(self):
        wait = 2.0
        while not self._stop.is_set():
            t0 = time.time()
            try:
                app = self._set_up()
                if app:
                    self._listen(app)
            except _Refused as e:
                self._say("bad", str(e))
                return
            except Exception as e:                        # (no internet, Discord restarting, ...)
                self._say("wait", f"Not connected ({e.__class__.__name__}) - trying again")
            wait = 2.0 if time.time() - t0 > 60 else min(wait * 2, 60.0)
            self._stop.wait(wait + random.random())

    def _set_up(self):
        """Check the token, find the webhook's server and put the commands there. -> application id, or None
        (not invited yet: try again in a moment)"""
        self._say("wait", "Connecting…")
        if not D.valid(self.webhook):
            raise _Refused("Paste your webhook link too: the bot only listens to that webhook's server.")
        code, app = call("GET", "/applications/@me", self.token)
        if code == 401:
            raise _Refused("Discord says this bot token is wrong. Reset it in the Developer Portal and paste the new one.")
        code2, hook = call("GET", self.webhook)
        if code2 in (401, 404):
            raise _Refused("Discord doesn't know this webhook any more.")
        if code != 200 or code2 != 200:
            raise OSError(f"Discord answered {code} / {code2}")
        self.guild = str(hook.get("guild_id") or "")
        for c in COMMANDS:
            code, _ = call("POST", f"/applications/{app['id']}/guilds/{self.guild}/commands", self.token,
                           {**c, "type": 1, "default_member_permissions": MANAGE_SERVER})
            if code in (403, 404):                        # not in that server yet
                self._say("invite", f"https://discord.com/oauth2/authorize?client_id={app['id']}"
                                    f"&scope=bot%20applications.commands&permissions=0&guild_id={self.guild}")
                return None
            if code not in (200, 201):
                raise OSError(f"Discord answered {code}")
        path = f"/applications/{app['id']}/guilds/{self.guild}/commands"
        code, there = call("GET", path, self.token)
        for c in there if code == 200 and isinstance(there, list) else ():
            if c.get("name") in OLD:
                call("DELETE", f"{path}/{c['id']}", self.token)
        return app["id"]

    def _listen(self, app_id):
        import websocket
        self.app_id = app_id
        code, gw = call("GET", "/gateway/bot", self.token)
        if code != 200:
            raise OSError(f"Discord answered {code}")
        url = gw["url"].rstrip("/") + "/?v=10&encoding=json"
        ws = self._ws = websocket.create_connection(
            url, timeout=20, sslopt={"context": D._ctx()} if url.startswith("wss") else None,
            header=[f"User-Agent: {D.UA}"])
        try:
            every = json.loads(ws.recv())["d"]["heartbeat_interval"] / 1000
            ws.send(json.dumps({"op": 2, "d": {"token": self.token, "intents": 0, "properties": {
                "os": "windows", "browser": "ps99-sniper", "device": "ps99-sniper"}}}))
            seq, acked, beat = None, True, time.time() + every * random.random()
            while not self._stop.is_set():
                if time.time() >= beat:
                    if not acked:
                        return                            # the connection is dead: open a new one
                    ws.send(json.dumps({"op": 1, "d": seq}))
                    acked, beat = False, time.time() + every
                ws.settimeout(max(0.05, min(1.0, beat - time.time())))
                try:
                    op, raw = ws.recv_data()
                except websocket.WebSocketTimeoutException:
                    continue
                if op == websocket.ABNF.OPCODE_CLOSE:
                    if int.from_bytes(raw[:2], "big") == 4004:
                        raise _Refused("Discord says this bot token is wrong. Reset it and paste the new one.")
                    return
                if op != websocket.ABNF.OPCODE_TEXT:
                    continue
                m = json.loads(raw)
                seq = m.get("s") or seq
                if m["op"] == 11:
                    acked = True
                elif m["op"] == 1:                        # Discord wants a sign of life right now
                    beat = 0
                    acked = True
                elif m["op"] in (7, 9):                   # "connect again"
                    return
                elif m["op"] == 0 and m.get("t") == "READY":
                    self._say("ok", f"Connected as {m['d']['user']['username']}: use /pause, /start, /status and /update in your server.")
                elif m["op"] == 0 and m.get("t") == "INTERACTION_CREATE":
                    self._command(m["d"])
        finally:
            self._ws = None
            try:
                ws.close()
            except Exception:
                pass

    def _command(self, d):
        name = (d.get("data") or {}).get("name")
        if d.get("type") != 2 or name not in [c["name"] for c in COMMANDS] or str(d.get("guild_id")) != self.guild:
            return
        user = (d.get("member") or {}).get("user") or {}
        who = user.get("global_name") or user.get("username") or "someone"
        # Discord wants to hear something within 3 seconds; the answer (maybe with a picture) follows right after
        call("POST", f"/interactions/{d['id']}/{d['token']}/callback", None, {"type": 5})
        options = {o.get("name"): o.get("value") for o in d["data"].get("options") or []}
        threading.Thread(target=self._answer, args=(name, who, d["token"], options), daemon=True).start()

    def _answer(self, name, who, token, options):
        pictures, plain = [], None
        try:
            answer = self.on_command(name, who, options)
            if isinstance(answer, tuple):
                answer, pictures, plain = answer
        except Exception as e:
            answer = f"That didn't work: {e}"
        body = {"content": answer, "allowed_mentions": {"parse": []}}
        path = f"/webhooks/{self.app_id}/{token}/messages/@original"
        # (two loose pictures would be cropped to squares side by side: one card each keeps them whole)
        cards = [{"color": D.PURPLE, "image": {"url": f"attachment://{D.picture_name(p)}"}} for p in pictures]
        if not pictures or call("PATCH", path, None, {**body, "embeds": cards}, pictures)[0] != 200:
            call("PATCH", path, None, {**body, "content": plain or answer})
