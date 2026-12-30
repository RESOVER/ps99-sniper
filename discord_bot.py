"""/pause, /start, /status and /update from Discord: your own bot, connected from this app while it is open.

It takes these four commands and the Buy button under "Pet close to your price", and only in the server your webhook posts to. By default only members with "Manage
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
            {"name": "start", "description": "Start the PS99 Sniper macro, or let it go on if it is paused"},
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
# what it needs in the webhook's channel to post "Pet close to your price" itself (only a bot's message can have a button)
SEE, WRITE, CARDS, FILES, ROLES = 1 << 10, 1 << 11, 1 << 14, 1 << 15, 1 << 17        # (ROLES: ping any role)
RIGHTS = SEE | WRITE | CARDS | FILES | ROLES


def button(label, custom_id, off=False):
    return [{"type": 1, "components": [{"type": 2, "style": 3, "label": label[:80], "custom_id": custom_id[:100],
                                        "disabled": bool(off)}]}]


def buy_button(price: int, words: str, pet_key: str):
    """The green button. Discord doesn't allow a taller one, so blanks at the sides make it wide."""
    return button("\u2800" * 5 + f"Buy for {words}" + "\u2800" * 5, f"buy|{price}|{pet_key}")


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

    on_buy = None                    # (pet key, price, who, finish) -> "" (going for it) or why not
    channel = ""                     # the webhook's channel
    lacks = RIGHTS                   # which of the RIGHTS it doesn't have there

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
        self.guild, self.channel = str(hook.get("guild_id") or ""), str(hook.get("channel_id") or "")
        self.app_id, self.me = app["id"], str((app.get("bot") or {}).get("id") or app["id"])
        for c in COMMANDS:
            code, _ = call("POST", f"/applications/{app['id']}/guilds/{self.guild}/commands", self.token,
                           {**c, "type": 1, "default_member_permissions": MANAGE_SERVER})
            if code in (403, 404):                        # not in that server yet
                self._say("invite", self._invite())
                return None
            if code not in (200, 201):
                raise OSError(f"Discord answered {code}")
        path = f"/applications/{app['id']}/guilds/{self.guild}/commands"
        code, there = call("GET", path, self.token)
        for c in there if code == 200 and isinstance(there, list) else ():
            if c.get("name") in OLD:
                call("DELETE", f"{path}/{c['id']}", self.token)
        return app["id"]

    def _invite(self):
        return (f"https://discord.com/oauth2/authorize?client_id={self.app_id}"
                f"&scope=bot%20applications.commands&permissions={RIGHTS}&guild_id={self.guild}")

    def _missing_rights(self) -> int:
        """Which of the RIGHTS the bot doesn't have in the webhook's channel (Discord's own way to work it out)."""
        code, channel = call("GET", f"/channels/{self.channel}", self.token)
        if code in (401, 403, 404):
            return RIGHTS
        code2, roles = call("GET", f"/guilds/{self.guild}/roles", self.token)
        code3, member = call("GET", f"/guilds/{self.guild}/members/{self.me}", self.token)
        if not code == code2 == code3 == 200:
            raise OSError(f"Discord answered {code} / {code2} / {code3}")
        mine, rights = {self.guild, *member.get("roles", [])}, 0
        for r in roles:
            if r["id"] in mine:
                rights |= int(r["permissions"])
        if rights & 8:                                    # (Administrator)
            return 0
        rules = {o["id"]: o for o in channel.get("permission_overwrites") or []}
        for group in ([self.guild], mine - {self.guild}, [self.me]):
            rows = [rules[i] for i in group if i in rules]
            for o in rows:
                rights &= ~int(o["deny"])
            for o in rows:
                rights |= int(o["allow"])
        return RIGHTS & ~rights

    def _look_at_rights(self):
        self.lacks = self._missing_rights()
        if self.lacks:
            self._say("rights", self._invite())
        else:
            self._say("ok", self._connected())

    def _connected(self):
        return f"Connected as {self.name}: use /pause, /start, /status and /update in your server."

    def send(self, payload, image, buttons) -> bool:
        """Post a message with buttons in the webhook's channel. False: it can't (then the webhook sends it)."""
        if self.lacks or not self.channel or self._stop.is_set():
            return False
        body = {k: v for k, v in payload.items() if k != "username"}
        picture = D._jpeg(image) if image else None
        if picture:
            body["embeds"] = [{**body["embeds"][0], "image": {"url": f"attachment://{D.picture_name(picture)}"}}]
        for _ in range(3):
            code, answer = call("POST", f"/channels/{self.channel}/messages", self.token, {**body, "components": buttons},
                                [picture] if picture else ())
            if code != 429:
                break
            time.sleep(min(max(float(answer.get("retry_after") or 1), 0.5), 10))
        if code == 403:
            self.lacks = RIGHTS                           # (somebody changed the channel: looked at again in a moment)
        return code in (200, 201)

    def _listen(self, app_id):
        import websocket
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
            look = float("inf")
            while not self._stop.is_set():
                if time.time() >= look:                   # may it write in the channel (now)?
                    try:
                        self._look_at_rights()
                    except OSError:                       # (Discord is slow: the commands work, the rest in a moment)
                        self._say("ok", self._connected())
                    look = time.time() + (15 if self.lacks else 600)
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
                    self.name, look = m["d"]["user"]["username"], 0.0
                elif m["op"] == 0 and m.get("t") == "INTERACTION_CREATE":
                    if m["d"].get("type") == 3:
                        self._pressed(m["d"])
                    else:
                        self._command(m["d"])
        finally:
            self._ws = None
            try:
                ws.close()
            except Exception:
                pass

    def _pressed(self, d):
        """The green button under a message."""
        parts = str((d.get("data") or {}).get("custom_id")).split("|", 2)
        if len(parts) != 3 or parts[0] != "buy" or not parts[1].isdigit() or str(d.get("guild_id")) != self.guild:
            return
        member, message = d.get("member") or {}, str((d.get("message") or {}).get("id"))
        user = member.get("user") or {}
        who = user.get("global_name") or user.get("username") or "someone"
        custom_id = "|".join(parts)

        def finish(ok, text, again=True):
            """The macro is back from its try (called from its own thread)."""
            threading.Thread(target=self._finished, args=(message, custom_id, str(user.get("id")), ok, text, again),
                             daemon=True).start()
        if not int(member.get("permissions") or 0) & (32 | 8):
            why = "Only members with Manage Server can buy, because it spends the owner's diamonds."
        elif not self.on_buy:
            why = "This app can't do that."
        else:
            why = self.on_buy(parts[2], int(parts[1]), who, finish)
        answer = ({"type": 4, "data": {"content": why, "flags": 64}} if why else       # (only the one who pressed sees it)
                  {"type": 7, "data": {"components": button("Going back for it…", custom_id, off=True)}})
        call("POST", f"/interactions/{d['id']}/{d['token']}/callback", None, answer)

    def _finished(self, message, custom_id, user_id, ok, text, again):
        path = f"/channels/{self.channel}/messages"
        try:
            call("PATCH", f"{path}/{message}", self.token,
                 {"components": button("Bought" if ok else "Try again" if again else "Buying failed", custom_id, off=ok or not again)})
            if not ok:                                    # (a purchase has its own message already)
                call("POST", path, self.token, {"content": f"<@{user_id}> **Buying failed.** {text}",
                                                "allowed_mentions": {"parse": [], "users": [user_id]},
                                                "message_reference": {"message_id": message, "fail_if_not_exists": False}})
        except Exception:                                 # (no internet: the app's log has it, too)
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
