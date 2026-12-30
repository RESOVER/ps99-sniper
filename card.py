"""The picture /status answers with: every pet with its icon, the cheapest price seen and what was bought."""
import io
import os

BACK, TEXT, MUTED, GOOD, LINE = "#17181b", "#ededf0", "#a9aab3", "#7fd6a8", "#2a2b31"
VARIANTS = {"Golden": "#f0c65a", "Rainbow": "#f49ac1", "Shiny": "#8fd8f8"}
K = 2                                # drawn at twice the size, so it is sharp on a phone too
WIDTH, ROW, ICON, PAD, MOST = 440, 52, 38, 18, 20


SHINE = "#cfeefc"


def variant_colour(variant, other):
    """The colour of "Golden", "Rainbow shiny" ...: the one of its first word."""
    return VARIANTS.get(str(variant).split(" ")[0].capitalize(), other)


def shine(im, radius):
    """Mark a square icon as Shiny, as the game does it: a silver frame, and a sparkle in its corner. (RGB or RGBA; its
    size in pixels should be 2-3 times the shown one, so the lines are smooth)"""
    from PIL import ImageDraw
    n, d = im.width, ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, n - 1, n - 1), radius=radius, outline=SHINE, width=max(2, round(n * 0.065)))
    c, r = (n * 0.77, n * 0.23), n * 0.19

    def star(r, fill):
        k = 0.30 * r
        d.polygon([(c[0], c[1] - r), (c[0] + k, c[1] - k), (c[0] + r, c[1]), (c[0] + k, c[1] + k),
                   (c[0], c[1] + r), (c[0] - k, c[1] + k), (c[0] - r, c[1]), (c[0] - k, c[1] - k)], fill=fill)
    d.ellipse((c[0] - r * 1.05, c[1] - r * 1.05, c[0] + r * 1.05, c[1] + r * 1.05), fill="#1c2a38")
    star(r * 0.92, "#ffffff")
    return im


def _font(size, bold=False):
    from PIL import ImageFont
    here = [os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "seguisb.ttf" if bold else "segoeui.ttf")]
    try:
        import customtkinter
        here.append(os.path.join(os.path.dirname(customtkinter.__file__), "assets", "fonts", "Roboto",
                                 "Roboto-Medium.ttf" if bold else "Roboto-Regular.ttf"))
    except ImportError:
        pass
    for path in here:
        try:
            return ImageFont.truetype(path, round(size * K))
        except OSError:
            continue
    return ImageFont.load_default(round(size * K))


def _short(d, text, font, room):
    if d.textlength(text, font=font) <= room:
        return text
    while text and d.textlength(text + "…", font=font) > room:
        text = text[:-1]
    return text.rstrip() + "…"


def draw(title, sub, rows, foot) -> bytes:
    """rows: [{"name", "variant", "icon" (PIL picture or None), "price" (text or ""), "note", "good"}] -> PNG"""
    from PIL import Image, ImageDraw
    more, rows = len(rows) - MOST, rows[:MOST]
    top, bottom = 62, 38
    im = Image.new("RGB", (WIDTH * K, (top + ROW * len(rows) + bottom) * K), BACK)
    d = ImageDraw.Draw(im)
    d.text((PAD * K, 11 * K), title, font=_font(20, True), fill=TEXT)
    d.text((PAD * K, 36 * K), sub, font=_font(13), fill=MUTED)
    big, small, right = _font(15, True), _font(12.5), (WIDTH - PAD) * K
    for i, r in enumerate(rows):
        y = (top + ROW * i) * K
        d.line((PAD * K, y, right, y), fill=LINE, width=K)
        x, mid = PAD * K, y + ROW * K // 2
        if r.get("icon") is not None:
            n = ICON * K
            pic = r["icon"].convert("RGB").resize((n, n), Image.LANCZOS)
            if "shiny" in r["variant"].lower():
                pic = shine(pic.resize((n * 2, n * 2), Image.LANCZOS), n * 2 // 5).resize((n, n), Image.LANCZOS)
            mask = Image.new("L", (n * 2, n * 2), 0)
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, n * 2 - 1, n * 2 - 1), radius=n * 2 // 5, fill=255)
            im.paste(pic, (x, mid - n // 2), mask.resize((n, n), Image.LANCZOS))
        x += (ICON + 14) * K
        colour = GOOD if r.get("good") else TEXT if r["price"] else MUTED
        price, note = r["price"] or "–", r["note"]
        d.text((right, mid - 1 * K), price, font=_font(17, True), fill=colour, anchor="rs")
        d.text((right, mid + 6 * K), note, font=small, fill=GOOD if r.get("good") else MUTED, anchor="rt")
        room = right - x - 16 * K
        d.text((x, mid - 2 * K), _short(d, r["name"], big, room - d.textlength(price, font=_font(17, True))), font=big,
               fill=TEXT, anchor="ls")
        d.text((x, mid + 6 * K), r["variant"], font=small, fill=variant_colour(r["variant"], MUTED), anchor="lt")
    y = (top + ROW * len(rows)) * K
    d.line((PAD * K, y, right, y), fill=LINE, width=K)
    d.text((PAD * K, y + 10 * K), foot + (f" {more} more pets aren't shown." if more > 0 else ""), font=_font(13), fill=MUTED)
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()
